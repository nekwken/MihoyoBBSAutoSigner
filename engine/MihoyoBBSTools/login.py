import hashlib
import json
import random
import re
import string
import time
import uuid
from copy import deepcopy
from urllib.parse import quote

import config
import setting
from error import CookieError, StokenError
from loghelper import log
from request import http

headers = setting.headers.copy()
headers.pop("DS")
headers.pop("Origin")
headers.pop("Referer")


def login():
    if not config.config["account"]["cookie"]:
        log.error("请填入 Cookies！")
        config.clear_cookie()
        raise CookieError('No cookie')
    if config.config['account']['stoken'] == "":
        log.error("无 Stoken 请手动填入 stoken！")
        raise StokenError('no stoken')
    uid = get_uid()
    if uid is None:
        log.error("cookie 缺少 UID，请重新抓取 bbs 的 cookie")
        config.clear_cookie()
        raise CookieError('Cookie expires')
    config.config["account"]["stuid"] = uid
    if require_mid():
        config.config["account"]["mid"] = get_mid()
    log.info("登录成功！")
    log.info("正在保存 Config！")
    config.save_config()


def get_login_ticket() -> str:
    ticket_match = re.search(r'login_ticket=(.*?)(?:;|$)', config.config["account"]["cookie"])
    return ticket_match.group(1) if ticket_match else None


def get_mid() -> str:
    mid = re.search(r'(account_mid_v2|ltmid_v2|mid)=(.*?)(?:;|$)', config.config["account"]["cookie"])
    return mid.group(2) if mid else None


def get_uid():
    uid = None
    uid_match = re.search(r"(account_id|ltuid|login_uid|ltuid_v2|account_id_v2)=(\d+)",
                          config.config["account"]["cookie"])
    if uid_match is None:
        return uid
    uid = uid_match.group(2)
    return uid


def get_stoken(login_ticket: str, uid: str) -> str:
    data = http.get(url=setting.bbs_get_multi_token_by_login_ticket,
                    params={"login_ticket": login_ticket, "token_types": "3", "uid": uid},
                    headers=headers).json()
    if data["retcode"] == 0:
        return data["data"]["list"][0]["token"]
    else:
        log.error("login_ticket（只有半小时有效期）已失效,请重新登录米游社抓取 cookie")
        config.clear_cookie()
        raise CookieError('Cookie expires')


_PASSPORT_EXCHANGE_URL = "https://passport-api.mihoyo.com/account/ma-cn-session/app/exchange"
_PASSPORT_SALT = "JwYDpKvLj6MrMqqYU6jTKF17KNO2PXoS"   # app 侧 DS2 的 K2 盐


def _passport_ds(body_obj: dict) -> str:
    """passport 接口的 DS2：K2 盐，b= 为紧凑 JSON。"""
    t = str(int(time.time()))
    r = "".join(random.choices(string.ascii_letters + string.digits, k=6))
    b = json.dumps(body_obj, separators=(",", ":"), ensure_ascii=False)
    raw = f"salt={_PASSPORT_SALT}&t={t}&r={r}&b={b}&q="
    return f"{t},{r},{hashlib.md5(raw.encode('utf-8')).hexdigest()}"


def _passport_headers() -> dict:
    dev = config.config.get("device", {})
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "okhttp/4.9.3",
        "x-rpc-app_id": setting.mihoyobbs_verify_key,
        "x-rpc-client_type": "2",
        "x-rpc-device_id": dev.get("id", ""),
        "x-rpc-device_fp": dev.get("fp", ""),
        "x-rpc-device_name": quote("OnePlus PJX110"),
        "x-rpc-device_model": "PJX110",
        "x-rpc-sys_version": "16",
        "x-rpc-game_biz": "bbs_cn",
        "x-rpc-app_version": setting.mihoyobbs_version,
        "x-rpc-sdk_version": "2.42.0",
        "x-rpc-lifecycle_id": str(uuid.uuid4()),
        "x-rpc-account_version": "2.42.0",
        "Host": "passport-api.mihoyo.com",
        "Cookie": f"stoken={config.config['account']['stoken']};mid={config.config['account']['mid']}",
    }


def refresh_web_tokens() -> dict:
    """用 stoken 通过 passport `app/exchange` 换新的 cookie_token / ltoken。

    2026-12 起旧接口 `/auth/api/getCookieAccountInfoBySToken` 返回 `-464`（已弃用），
    不能再用它判断 stoken 是否失效。这里只做只读的换取，不修改配置；
    任何失败都只返回空 dict / 部分结果，**绝不删除 stoken**（stoken 仍可用于 bbs-api，
    误删会把一次可自愈的 cookie 过期变成「必须重新登录」）。
    """
    out = {}
    acc = config.config.get("account", {})
    stoken, mid = acc.get("stoken") or "", acc.get("mid") or ""
    if not stoken or not mid or stoken == "StokenError":
        log.warning("缺少可用的 stoken/mid，无法刷新 CookieToken")
        return out
    for dst, key in ((4, "cookie_token"), (2, "ltoken")):
        body = {
            "src_token": {"token": stoken, "token_type": 1},
            "mid": mid,
            "dst_token_type": dst,
        }
        try:
            header = _passport_headers()
            header["DS"] = _passport_ds(body)
            payload = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
            resp = http.post(url=_PASSPORT_EXCHANGE_URL, headers=header, data=payload)
            data = resp.json()
        except Exception as e:
            log.warning(f"刷新 {key} 异常：{type(e).__name__}: {e}")
            continue
        if data.get("retcode") != 0:
            log.warning(f"刷新 {key} 失败：retcode={data.get('retcode')} message={data.get('message')!r}")
            continue
        tok = (data.get("data") or {}).get("token") or ""
        if isinstance(tok, dict):
            tok = tok.get("token") or ""
        tok = str(tok).strip()
        if tok:
            out[key] = tok
    return out


def get_cookie_token_by_stoken():
    """兼容旧调用方：返回新的 cookie_token 字符串；失败返回 None（不删 stoken）。"""
    tok = refresh_web_tokens().get("cookie_token") or ""
    return tok or None


def update_cookie_token() -> bool:
    log.info("CookieToken 失效，尝试刷新")
    tokens = refresh_web_tokens()
    new_token = tokens.get("cookie_token") or ""
    if not new_token:
        log.warning("CookieToken 刷新失败（保留现有 stoken，稍后会自动重试）")
        return False
    raw = config.config["account"].get("cookie") or ""
    kv = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            kv[k.strip()] = v.strip()
    kv["cookie_token"] = new_token
    kv["cookie_token_v2"] = new_token
    new_ltoken = tokens.get("ltoken") or ""
    if new_ltoken:
        kv["ltoken"] = new_ltoken
        kv["ltoken_v2"] = new_ltoken
    config.config["account"]["cookie"] = "; ".join(f"{k}={v}" for k, v in kv.items() if v)
    config.save_config()
    log.info("CookieToken 刷新成功" + ("（ltoken 一并刷新）" if new_ltoken else ""))
    return True


def require_mid() -> bool:
    """
    判断是否需要mid

    :return: 是否需要mid
    """
    if config.config["account"]["stoken"].startswith("v2_"):
        return True
    return False


def get_stoken_cookie() -> str:
    """
    获取带stoken的cookie

    :return: 正确的stoken的cookie
    """
    cookie = f"stuid={config.config['account']['stuid']};stoken={config.config['account']['stoken']}"
    if require_mid():
        if config.config['account']['mid']:
            cookie += f";mid={config.config['account']['mid']}"
        else:
            log.error(f"v2_stoken 需要 mid 参数")
            raise CookieError(f"cookie require mid parament")
    return cookie
