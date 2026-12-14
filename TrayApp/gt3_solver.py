from __future__ import annotations

"""极验三代（gt + challenge）求解窗口 —— 社区签到 1034 触发的那种验证码。

与 `aigis_solver.py`（极验四代 / aigis）的关系：
  · 四代走 `x-rpc-aigis` 头，用 gt4.js + `initGeetest4`，回传
    `{lot_number, captcha_output, pass_token, gen_time}`（登录用）。
  · **三代走 `createVerification` 拿到的 gt/challenge**（实测：该接口免鉴权，返回
    `{gt, challenge, new_captcha:1}`，没有 `use_v4`/`risk_type`），用 `gt.0.5.2.js` +
    `initGeetest`，回传 `{geetest_challenge, geetest_validate, geetest_seccode}`，
    再由引擎调 `verifyVerification` 换 `x-rpc-challenge`（社区签到用）。

本模块只负责"把组件跑起来、把结果取回来"：加载极验官方脚本、由人完成验证（或将来接自动
点击），然后返回 `{"challenge": ..., "validate": ..., "seccode"?: ...}` 供引擎使用。
架构与 `aigis_solver` 保持一致：本地起一个临时 HTTP 服务托管页面，webview 跑在**独立进程**里
（避免 pywebview 与 Tk 主线程冲突），拿不到 webview 时退回系统浏览器。
"""
import ipaddress
import json
import multiprocessing as mp
import os
import socket
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event, Thread
from typing import Any
import urllib.parse

try:
    from app_config import HOME
    ASSETS = HOME / "assets"
except Exception:
    ASSETS = Path(__file__).resolve().parent / "assets"

GT3_PATH = ASSETS / "gt.0.5.2.js"
# 版本很关键：参照 FufuLauncher（Windows + WebView2 跑米游社验证码，2060★）用的是 0.5.2；
# 我们先前用 static/js/gt.0.4.9.js，面板会永久停在"智能验证检测中"（display:none）。
GT3_URLS = [
    "https://static.geetest.com/static/js/gt.0.5.2.js",
    "https://static.geetest.com/static/tools/gt.js",
]

GT3_HOSTS = {"static.geetest.com"}  # 允许下载验证组件的主机白名单

# 极验三代接口：把页面的这些请求代理到本机服务，好处是
#   ① 请求/响应都在我们手里（能看清它到底拿到了什么、报了什么错）；
#   ② 可以替上游带上正确的 Referer/UA（页面自己带的是 127.0.0.1）；
#   ③ 页面里不必再注入任何拦截 JS（那类 monkey-patching 容易被安全扫描判定为代码注入）。
GT3_API_HOST = "api.geetest.com"
GT3_API_PATHS = {"/gettype.php", "/get.php", "/ajax.php", "/register.php"}
_GT3_API_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")

_GT3_CACHE = ""

_STATUS_PATH: Path | None = None

# 组件初始化参数（可由 solve_gt3_in_window 的调用方覆盖，见 set_widget_options）：
#   product    —— 极验三代的展示形态：bind（绑在容器里）/ float / popup
#   call_verify—— 是否在 init 回调里立刻调 verify()（怀疑过早调用会把它的状态机卡在 loading）
_WIDGET_PRODUCT = ""       # 留空 = 不传 product，用极验默认（参照 mi-Tech 的可用实现）
_WIDGET_CALL_VERIFY = False
# 是否让页面走本机代理调极验接口。默认关：开了会把页面里的 protocol 降成 http://，
# 导致组件对 apiv6.geetest.com/ajax.php 也走明文，进而退化成"离线模式"——
# 产物是 seccode = `<validate>|jordan`（离线占位符），米游社服务端不认（实测 -1 拼图已过期）。
_WIDGET_USE_PROXY = False


def set_widget_options(product: str | None = None, call_verify: bool | None = None,
                       use_proxy: bool | None = None) -> None:
    global _WIDGET_PRODUCT, _WIDGET_CALL_VERIFY, _WIDGET_USE_PROXY
    if product is not None:
        _WIDGET_PRODUCT = product
    if call_verify is not None:
        _WIDGET_CALL_VERIFY = call_verify
    if use_proxy is not None:
        _WIDGET_USE_PROXY = use_proxy


def set_status_log(path) -> None:
    """登记状态日志文件：页面里每一步都会 POST /log 到这里，便于无人值守排查。"""
    global _STATUS_PATH
    try:
        _STATUS_PATH = Path(path)
        _STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        _STATUS_PATH = None


def _append_status(text: str) -> None:
    if _STATUS_PATH is None:
        return
    try:
        with _STATUS_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {text}\n")
    except Exception:
        pass


def _proxy_api(path: str, query: str) -> tuple[bytes, int, str]:
    """把页面对极验接口的请求转发到 api.geetest.com，并把响应原文记下来。

    目标主机是常量、路径走白名单、且强制 https + 公网 IP + 不跟随重定向。
    """
    if path not in GT3_API_PATHS:
        return b"", 404, "text/plain"
    url = f"https://{GT3_API_HOST}{path}" + (f"?{query}" if query else "")
    try:
        _assert_public_host(url, {GT3_API_HOST})
        import httpx

        r = httpx.get(url, timeout=25, follow_redirects=False, headers={
            "User-Agent": _GT3_API_UA,
            "Referer": "https://webstatic.mihoyo.com/",   # 替页面带上站点的真实来源
            "Accept": "*/*",
        })
        body = r.content
        brief = body[:300].decode("utf-8", "ignore").replace("\n", " ")
        _append_status(f"[代理] {path} {query[:120]} → {r.status_code} {len(body)}B :: {brief}")
        # 响应原文留档，便于事后研究题目数据
        try:
            if _STATUS_PATH is not None:
                d = _STATUS_PATH.parent / "api_dumps"
                d.mkdir(parents=True, exist_ok=True)
                name = f"{time.strftime('%H%M%S')}_{path.strip('/')}.txt"
                (d / name).write_bytes(body)
        except Exception:
            pass
        return body, r.status_code, r.headers.get("content-type", "application/javascript")
    except Exception as e:
        _append_status(f"[代理] {path} 失败：{type(e).__name__}: {e}")
        return b"", 502, "text/plain"


def _assert_public_host(url: str, hosts: set[str] | None = None) -> None:
    """协议 / 主机 / 解析后 IP 三重校验：只允许指定白名单里的公网 https。"""
    allowed = hosts if hosts is not None else GT3_HOSTS
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"只允许 https：{parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if host not in allowed:
        raise ValueError(f"主机不在白名单：{host}")
    for info in socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"解析到非公网地址，拒绝请求：{ip}")


def _load_gt3_js() -> str:
    """优先用本地缓存的极验三代脚本；没有就下载一次并落盘。"""
    global _GT3_CACHE
    if _GT3_CACHE:
        return _GT3_CACHE
    if GT3_PATH.exists():
        try:
            _GT3_CACHE = GT3_PATH.read_text(encoding="utf-8")
            return _GT3_CACHE
        except Exception:
            pass
    try:
        import httpx

        for url in GT3_URLS:
            try:
                _assert_public_host(url)
                r = httpx.get(url, timeout=20, follow_redirects=False,
                              headers={"User-Agent": "Mozilla/5.0",
                                       "Referer": "https://static.geetest.com/"})
                if r.status_code == 200 and len(r.content) > 1000:
                    text = r.text
                    try:
                        ASSETS.mkdir(parents=True, exist_ok=True)
                        GT3_PATH.write_text(text, encoding="utf-8")
                    except Exception:
                        pass
                    _GT3_CACHE = text
                    return text
            except Exception:
                continue
    except Exception:
        pass
    return ""


def _html_for(gt: str, challenge: str, port: int | None = None) -> str:
    gt3 = _load_gt3_js()
    if gt3:
        script_block = "<script>\n" + gt3 + "\n</script>"
        script_note = "已内嵌本地 gt.0.5.2.js"
    else:
        script_block = "".join(
            f'<script src="{u}" onerror="window.__gtFail=(window.__gtFail||0)+1"></script>'
            for u in GT3_URLS
        )
        script_note = "使用在线 gt.0.5.2.js"

    post_js = ""
    finish_target = "pywebview"
    if port:
        finish_target = "http"
        post_js = f"""
    fetch('http://127.0.0.1:{port}/done', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(out)
    }}).then(function() {{
      document.body.innerHTML = '<h2>验证成功</h2><p>可以关闭本页，返回应用。</p>';
    }}).catch(function(e) {{ st('回传失败：' + e); }});
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>图形验证</title>
<style>
  html, body {{ height: 100%; }}
  body {{ font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; margin: 0; padding: 16px;
         background: #F3F4F6; color: #1F2937; }}
  h2 {{ font-size: 15px; margin: 0 0 6px; }}
  p {{ font-size: 12px; color: #6B7280; margin: 0 0 12px; }}
  #status {{ margin-top: 12px; font-size: 12px; color: #2563EB; min-height: 36px; white-space: pre-wrap; }}
  #box {{ background: #fff; border: 1px solid #E5E7EB; border-radius: 10px; padding: 14px; }}
  #captcha {{ min-height: 60px; }}
</style>
{_INSTR_JS}
{script_block}
</head>
<body>
  <div id="box">
    <h2>请完成图形验证</h2>
    <p>脚本源：{script_note} · 通过后自动返回</p>
    <div id="captcha"></div>
    <div id="status">正在检查极验脚本…</div>
  </div>
<script>
(function () {{
  var GT = {json.dumps(gt)};
  var CH = {json.dumps(challenge)};
  var PROXY = {json.dumps(("127.0.0.1:%d" % port) if (port and _WIDGET_USE_PROXY) else "")};
  var done = false;
  window.__gt3st = st;                       // 供外部的诊断脚本回调
  function st(t) {{
    try {{ document.getElementById('status').textContent = t; }} catch (e) {{}}
    try {{
      fetch('/log', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{t: t, at: Date.now()}})}}).catch(function () {{}});
    }} catch (e) {{}}
  }}
  window.onerror = function (m) {{ st('脚本错误：' + m); }};

  function pack(raw) {{
    var v = raw || {{}};
    var ch = v.geetest_challenge || v.challenge || CH;
    var va = v.geetest_validate || v.validate || '';
    var se = v.geetest_seccode || v.seccode || '';
    return {{challenge: ch, validate: va, seccode: se, _gt: GT}};
  }}

  function post(out) {{
    if (done) return;
    done = true;
    try {{
      if (window.pywebview && window.pywebview.api && window.pywebview.api.on_success) {{
        window.pywebview.api.on_success(out);
        return;
      }}
    }} catch (e) {{}}
    {post_js}
  }}

  function cancel() {{
    if (done) return;
    done = true;
    try {{
      if (window.pywebview && window.pywebview.api && window.pywebview.api.on_cancel) {{
        window.pywebview.api.on_cancel({{cancelled: true}});
        return;
      }}
    }} catch (e) {{}}
  }}

  function start() {{
    if (typeof initGeetest !== 'function') {{
      st('无法加载极验脚本（gt.0.5.2.js）\\n请检查网络或系统代理后重试');
      return;
    }}
    st('极验脚本已加载，初始化…');
    var cfg = {{
      protocol: PROXY ? 'http://' : 'https://',
      gt: GT,
      challenge: CH,
      new_captcha: true,
      product: 'bind',
      offline: false
    }};
    if (PROXY) cfg.api_server = PROXY;   // 走本机代理：请求/响应可记录，且能替上游补 Referer
    // 配置照抄 FufuLauncher 的可用实现（Windows + WebView2 跑米游社验证码）：
    // protocol + gt + challenge + new_captcha + product:'bind' + api_server，
    // verify() 放在 onReady 里调、且不调 appendTo。
    initGeetest(cfg, function (captcha) {{
      window.__gt = captcha;
      st('等待组件就绪…');
      if (captcha.onReady) captcha.onReady(function () {{
        st('请完成验证');
        if ({json.dumps(_WIDGET_CALL_VERIFY)} && typeof captcha.verify === 'function') {{
          try {{ captcha.verify(); }} catch (e) {{ st('verify 调用失败：' + e); }}
        }}
      }});
      if (captcha.onSuccess) captcha.onSuccess(function () {{
        st('验证成功，正在返回…');
        post(pack(captcha.getValidate ? captcha.getValidate() : {{}}));
      }});
      if (captcha.onError) captcha.onError(function (e) {{
        st('验证出错：' + (e && e.msg ? e.msg : 'unknown'));
      }});
      if (captcha.onClose) captcha.onClose(function () {{
        st('验证被关闭');
        cancel();
      }});
      if ({json.dumps(_WIDGET_CALL_VERIFY)} && typeof captcha.verify === 'function') {{
        try {{ captcha.verify(); }} catch (e) {{}}
      }}
      // 兜底轮询：某些版本不触发 onSuccess
      var polls = 0;
      var iv = setInterval(function () {{
        polls++;
        var v = null;
        try {{ v = captcha.getValidate ? captcha.getValidate() : null; }} catch (e) {{}}
        if (v && (v.geetest_validate || v.geetest_challenge)) {{
          clearInterval(iv);
          post(pack(v));
        }}
        if (polls > 600) clearInterval(iv);
      }}, 500);
    }});
  }}

  if (document.readyState === 'complete') start();
  else window.addEventListener('load', start);
}})();
</script>
""" + _DIAG_JS + """
</body>
</html>
"""


def _serve_html(gt: str, challenge: str):
    done = Event()
    result: dict[str, Any] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path in GT3_API_PATHS:          # 极验接口 → 代理转发
                body, status, ctype = _proxy_api(parsed.path, parsed.query)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass
                return
            body = _html_for(gt, challenge, port=self.server.server_port).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path == "/log":                     # 页面把每一步状态回传，便于无人值守排查
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                try:
                    _append_status(str(json.loads(raw.decode("utf-8")).get("t") or ""))
                except Exception:
                    pass
                self.send_response(204)
                self.end_headers()
                return
            if self.path != "/done":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
            except Exception:
                parsed = {}
            result["validate"] = parsed
            _append_status("结果已回传：" + json.dumps(
                {k: (str(v)[:24] + "…" if isinstance(v, str) and len(str(v)) > 24 else v)
                 for k, v in parsed.items()}, ensure_ascii=False))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            done.set()

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/", done, result


# 请求日志（普通字符串；必须插在极验 loader 之前）：极验三代用 JSONP（script 标签）拉数据，
# 把每个 script 的 URL 与加载结果打回状态日志，就能知道它请求了什么、哪一步失败。
# 起因：面板卡在 loading（class 里还有 geetest_other_offline），但看不到它请求了哪些接口。
_INSTR_JS = """
<script>
(function () {
  function send(msg) {
    try {
      fetch('/log', {method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify({t: msg})}).catch(function () {});
    } catch (e) {}
    window.__gt3log = (window.__gt3log || []).concat([msg]);
  }
  window.__gt3send = send;
  try {
    var origin = Node.prototype.appendChild;
    Node.prototype.appendChild = function (node) {
      try {
        if (node && node.tagName === 'SCRIPT' && node.src) {
          var u = String(node.src);
          send('请求脚本：' + u.slice(0, 220));
          node.addEventListener('load', function () { send('脚本 ok：' + u.slice(0, 110)); });
          node.addEventListener('error', function () { send('脚本失败：' + u.slice(0, 220)); });
        }
      } catch (e) {}
      return origin.apply(this, arguments);
    };
  } catch (e) {}
  window.addEventListener('error', function (e) {
    send('JS 错误：' + (e && e.message ? e.message : 'unknown'));
  });
  send('注入式请求日志已就绪');
})();
</script>
"""
# 起因：窗口能初始化（onReady 触发）但界面上什么都没有，光看日志判断不了是空壳还是渲染到视野外。
_DIAG_JS = """
<script>
(function () {
  function st(t) { try { window.__gt3st && window.__gt3st(t); } catch (e) {} }
  function diag(tag) {
    try {
      var all = document.querySelectorAll('*');
      var c = document.getElementById('captcha');
      st('diag[' + tag + '] scrollH=' + document.body.scrollHeight + ' innerH=' + window.innerHeight +
         ' captcha.children=' + (c ? c.childElementCount : -1) + ' captcha.h=' + (c ? c.offsetHeight : -1) +
         ' captcha.htmlLen=' + (c ? c.innerHTML.length : -1) + ' 元素总数=' + all.length);
      var gts = [];
      for (var i = 0; i < all.length; i++) {
        var cls = all[i].className;
        if (typeof cls === 'string' && cls.indexOf('geetest') >= 0) {
          var r = all[i].getBoundingClientRect();
          gts.push(all[i].tagName + '.' + cls.slice(0, 36) + '@' + Math.round(r.left) + ',' + Math.round(r.top) +
                   ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
        }
      }
      st('diag[' + tag + '] geetest元素=' + gts.length + ' ' + gts.slice(0, 5).join(' | '));
      var p = document.querySelector('.geetest_panel');
      if (p) {
        st('diag[' + tag + '] 面板HTML=' + String(p.outerHTML).replace(/\\s+/g, ' ').slice(0, 700));
      }
      var c2 = document.getElementById('captcha');
      if (c2) {
        st('diag[' + tag + '] #captcha=' + String(c2.outerHTML).replace(/\\s+/g, ' ').slice(0, 300));
      }
      var big = null, bigA = 0;
      for (var i = 0; i < all.length; i++) {
        var r = all[i].getBoundingClientRect(), a = r.width * r.height;
        if (a > bigA) { bigA = a; big = all[i]; }
      }
      if (big) {
        var cs = getComputedStyle(big), r = big.getBoundingClientRect();
        st('diag[' + tag + '] 最大元素 ' + big.tagName + '.' + String(big.className).slice(0, 36) +
           ' ' + Math.round(r.width) + 'x' + Math.round(r.height) + '@' + Math.round(r.left) + ',' + Math.round(r.top) +
           ' pos=' + cs.position + ' z=' + cs.zIndex + ' opacity=' + cs.opacity +
           ' display=' + cs.display + ' vis=' + cs.visibility);
      }
      var w = window.__gt || null;
      if (w) {
        try {
          st('diag[' + tag + '] widget: type=' + (w.getType ? w.getType() : '?') +
             ' verify=' + (typeof w.verify) + ' appendTo=' + (typeof w.appendTo) +
             ' getValidate=' + (typeof w.getValidate));
        } catch (e) {}
      }
    } catch (e) { st('diag 失败：' + e); }
  }
  window.__gt3diag = diag;
  setTimeout(function () { diag('3s'); }, 3000);
  setTimeout(function () { diag('9s'); }, 9000);
})();
</script>
"""


_PARENT_RECT: tuple[int, int, int, int] | None = None

def set_parent_rect(rect: tuple[int, int, int, int] | None) -> None:
    """登记父窗口矩形（x, y, w, h），验证窗口将居中于其上。"""
    global _PARENT_RECT
    _PARENT_RECT = rect


def _dialog_pos(width: int, height: int, rect=None) -> tuple[int | None, int | None]:
    rect = rect if rect is not None else _PARENT_RECT
    if not rect:
        return None, None
    try:
        px, py, pw, ph = rect
        return int(px + (pw - width) / 2), int(py + (ph - height) / 2)
    except Exception:
        return None, None


def _webview_worker(url: str, out_path: str, rect=None) -> None:
    try:
        import webview
    except Exception:
        Path(out_path).write_text("", encoding="utf-8")
        return
    result: dict[str, Any] = {}

    class Api:
        def on_success(self, data):
            result["validate"] = data
            try:
                if webview.windows:
                    webview.windows[0].destroy()
            except Exception:
                pass
            return True

        def on_cancel(self, data):
            result["validate"] = data
            try:
                if webview.windows:
                    webview.windows[0].destroy()
            except Exception:
                pass
            return True

    try:
        x, y = _dialog_pos(460, 600, rect)
        webview.create_window(
            "米游社 · 图形验证",
            url=url,
            js_api=Api(),
            width=460,
            height=600,
            x=x,
            y=y,
            on_top=True,
            easy_drag=False,
        )
        webview.start(debug=False)
    except Exception:
        pass
    Path(out_path).write_text(
        json.dumps(result.get("validate") or {}, ensure_ascii=False), encoding="utf-8"
    )


def _solve_webview_process(url: str, timeout: float = 180) -> dict | None:
    fd, out_path = tempfile.mkstemp(prefix="gt3_", suffix=".json")
    os.close(fd)
    Path(out_path).write_text("{}", encoding="utf-8")
    ctx = mp.get_context("spawn")
    proc = ctx.Process(target=_webview_worker, args=(url, out_path, _PARENT_RECT), daemon=True)
    try:
        proc.start()
        proc.join(timeout=timeout)
    except Exception:
        pass
    # 超时/异常后子进程可能还活着：必须终止，否则 webview 泄漏在后台。
    try:
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=0.5)
    except Exception:
        pass
    data: dict = {}
    try:
        raw = Path(out_path).read_text(encoding="utf-8").strip()
        if raw:
            data = json.loads(raw)
    except Exception:
        data = {}
    try:
        Path(out_path).unlink(missing_ok=True)
    except Exception:
        pass
    return data or None


def solve_gt3_in_window(gt: str, challenge: str = "", timeout: int = 180) -> dict | None:
    """把极验三代组件跑起来让人过，返回 {"challenge", "validate", "seccode"?}（失败/取消 None）。

    `challenge` 可以留空：此时由组件自己 register 一个新 challenge（实测米游社下发的那条
    在组件内部第一条 get.php 后就失效，见本文件顶部注释）。

    `timeout` 是整次求解的总预算（秒）：webview 和系统浏览器回退共用同一个截止时间，
    只有 webview 没拿到结果时才在剩余预算内回退，不会叠加第二个完整 timeout。
    """
    if not gt:
        return None

    try:
        budget = max(0.0, float(timeout))
    except (TypeError, ValueError):
        budget = 180.0
    deadline = time.monotonic() + budget
    # 给超时后的子进程终止/回收预留一点时间，保证总耗时尽量落在 timeout 内。
    reserve = min(0.5, budget * 0.1)
    webview_timeout = max(0.0, budget - reserve)

    server, url, done, result = _serve_html(gt, challenge)
    validate = None
    try:
        if webview_timeout > 0:
            validate = _solve_webview_process(url, timeout=webview_timeout)
        if not validate and not done.is_set():
            remaining = deadline - time.monotonic()
            if remaining > 0:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
                done.wait(timeout=remaining)
            validate = result.get("validate") or None
        elif not validate:
            validate = result.get("validate") or None
    finally:
        try:
            server.shutdown()
        except Exception:
            pass

    if not validate or validate.get("cancelled"):
        return None
    out_validate = str(validate.get("validate") or "").strip()
    if not out_validate:
        return None
    out = {
        "challenge": str(validate.get("challenge") or challenge),
        "validate": out_validate,
    }
    # 组件自己算出来的 seccode 一并带回：引擎 verifyVerification 会优先用它，
    # 缺失时才回退到 validate + "|jordan"（离线占位符，服务端可能不认）。
    seccode = str(validate.get("seccode") or "").strip()
    if seccode:
        out["seccode"] = seccode
    return out
