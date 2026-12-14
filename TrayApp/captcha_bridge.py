from __future__ import annotations

"""托盘侧的"人工过验证码"接力（引擎 `captcha.py::_solve_manual` 的另一半）。

引擎在社区签到拿到 `retcode 1034` 时会去 `createVerification` 取 `gt`/`challenge`，
然后调用 `captcha.bbs_captcha()`。若没配打码平台，它会走 `_solve_manual`：
  1. **只在 `captcha_watch.json` 心跳新鲜（<15s）时才走这条路** —— 否则立刻返回 None，
     行为与改造前一致（不等待、不打扰）；
  2. 写 `captcha_request.json`：`{"id", "gt", "challenge", "kind", "created"}`；
  3. 轮询 `captcha_result.json`，等到同 id 的结果：
     `{"id", "validate", "challenge", "seccode"?}` 或 `{"id", "cancelled": true}`；
  4. 无论成功/超时，最后都会把这两个文件清掉（`_cleanup`）。

本模块补上第 1 步的心跳与第 2/3 步的应答：弹一个极验三代窗口让人过验证码
（窗口在独立进程里跑，见 `gt3_solver`），把结果写回去。于是社区签到不必再
"掏手机去 App 里手动打卡"，但**验证仍然由人完成**。
"""
import json
import threading
import time
from pathlib import Path
from typing import Callable

WATCH_NAME = "captcha_watch.json"
REQUEST_NAME = "captcha_request.json"
RESULT_NAME = "captcha_result.json"

HEARTBEAT_SEC = 5.0        # 心跳刷新间隔（引擎判定新鲜的上限是 15s）
POLL_SEC = 1.0             # 看请求的间隔
STALE_SEC = 300.0          # 超过这么久还没被消化的请求视为过期，直接忽略
SOLVE_TIMEOUT = 180        # 单个验证码最多等多久（引擎 manual_wait_sec 默认 240s，留 60s 余量）


class CaptchaBridge:
    """心跳 + 请求应答。所有异常都被吞掉：绝不能让托盘因为验证码而挂掉。"""

    def __init__(
        self,
        engine_dir: Path,
        on_status: Callable[[str], None] | None = None,
        solver: Callable[[str, str, int], dict | None] | None = None,
    ) -> None:
        self.dir = Path(engine_dir)
        self.on_status = on_status
        self._solver = solver          # 可注入（测试用）；默认用 gt3_solver
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._handled: set[str] = set()
        self._busy = False

    # ── 生命周期 ─────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="captcha-bridge")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ── 内部 ─────────────────────────────────────────────────────────────
    def _status(self, text: str) -> None:
        try:
            if self.on_status:
                self.on_status(text)
        except Exception:
            pass

    def _touch_watch(self) -> None:
        """刷新心跳文件（引擎据此判断"托盘在听"）。"""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / (WATCH_NAME + ".tmp")
            tmp.write_text("{}", encoding="utf-8")
            tmp.replace(self.dir / WATCH_NAME)
        except Exception:
            pass

    def _read_request(self) -> dict | None:
        try:
            p = self.dir / REQUEST_NAME
            if not p.exists():
                return None
            req = json.loads(p.read_text(encoding="utf-8"))
            return req if isinstance(req, dict) else None
        except Exception:
            return None           # 半截文件：下一轮再读

    def _write_result(self, payload: dict) -> None:
        try:
            tmp = self.dir / (RESULT_NAME + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.dir / RESULT_NAME)      # 原子替换，引擎不会读到半个文件
        except Exception as e:
            self._status(f"回写验证结果失败：{type(e).__name__}")

    def _solve(self, gt: str, challenge: str) -> dict | None:
        if self._solver is not None:
            return self._solver(gt, challenge, SOLVE_TIMEOUT)
        # 父窗口矩形由设置窗（Tk 主线程）写入 gt3_solver 的模块级缓存，
        # solve_gt3_in_window → _solve_webview_process 会直接把它传给 webview 子进程；
        # 桥线程本身不碰 Tk。
        from gt3_solver import solve_gt3_in_window
        return solve_gt3_in_window(gt, challenge, timeout=SOLVE_TIMEOUT)

    def _handle(self, req: dict) -> None:
        req_id = str(req.get("id") or "")
        gt = str(req.get("gt") or "")
        challenge = str(req.get("challenge") or "")
        created = float(req.get("created") or 0)
        if not req_id or not gt or not challenge:
            return
        if req_id in self._handled:
            return
        if created and (time.time() - created) > STALE_SEC:
            self._handled.add(req_id)          # 陈年请求：别再弹窗打扰
            return
        self._handled.add(req_id)
        if len(self._handled) > 64:
            self._handled = set(list(self._handled)[-32:])

        self._busy = True
        try:
            self._status("需要过验证码：请在弹出的窗口中完成…")
            got = self._solve(gt, challenge)
            if got and got.get("validate"):
                payload = {
                    "id": req_id,
                    "validate": str(got.get("validate") or ""),
                    "challenge": str(got.get("challenge") or challenge),
                }
                seccode = str(got.get("seccode") or "").strip()
                if seccode:
                    payload["seccode"] = seccode
                self._write_result(payload)
                self._status("验证码已完成，继续签到…")
            else:
                self._write_result({"id": req_id, "cancelled": True})
                self._status("验证码未完成（已取消或超时）")
        except Exception as e:
            self._write_result({"id": req_id, "cancelled": True})
            self._status(f"过验证码出错：{type(e).__name__}")
        finally:
            self._busy = False

    def _loop(self) -> None:
        last_beat = 0.0
        while not self._stop.is_set():
            now = time.time()
            if now - last_beat >= HEARTBEAT_SEC:
                self._touch_watch()
                last_beat = now
            if not self._busy:
                req = self._read_request()
                if req:
                    self._handle(req)
            self._stop.wait(POLL_SEC)


def start_for(cfg, on_status=None) -> CaptchaBridge | None:
    """按托盘配置起一个桥；取不到引擎目录就返回 None（不报错）。"""
    try:
        from app_config import engine_config_path
        path = engine_config_path(create=True)
        bridge = CaptchaBridge(Path(path).parent, on_status=on_status)
        bridge.start()
        return bridge
    except Exception:
        return None
