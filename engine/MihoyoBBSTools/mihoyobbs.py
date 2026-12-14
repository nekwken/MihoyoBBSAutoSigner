import json
import random
import time

import captcha
import config
import login
import setting
import tools
from error import StokenError
from loghelper import log
from request import http


def wait():
    time.sleep(random.randint(3, 8))


class Mihoyobbs:
    def __init__(self):
        self.today_get_coins = 0
        self.today_have_get_coins = 0
        self.have_coins = 0
        self.bbs_config = config.config["mihoyobbs"]
        self.bbs_list = [setting.mihoyobbs_List.get(i) for i in self.bbs_config["checkin_list"]
                         if setting.mihoyobbs_List.get(i) is not None]
        # 与 App 2.114.0 请求格式保持一致
        self.headers = {
            "DS": tools.get_ds2("", ""),
            "cookie": login.get_stoken_cookie(),
            "x-rpc-client_type": setting.mihoyobbs_Client_type,
            "x-rpc-app_version": setting.mihoyobbs_version,
            "x-rpc-sys_version": "16",
            "x-rpc-channel": "miyousheluodi",
            "x-rpc-device_id": config.config["device"]["id"],
            "x-rpc-device_name": config.config["device"]["name"],
            "x-rpc-device_model": config.config["device"]["model"],
            "Referer": "https://app.mihoyo.com",
            "x-rpc-verify_key": setting.mihoyobbs_verify_key,
            "Content-Type": "application/json; charset=UTF-8",
            "Host": "bbs-api.miyoushe.com",
            "Connection": "Keep-Alive",
            "Accept-Encoding": "gzip",
            "User-Agent": "okhttp/4.9.3"
        }
        if config.config["device"]["fp"] != "":
            self.headers["x-rpc-device_fp"] = config.config["device"]["fp"]
        # 2.114.0 起米游币仅打卡发放；看帖/点赞/分享奖励已下线（见 10-miyoubbs-tasks）
        self.task_do = {"sign": False}
        # 本次社区签到是否被验证码拦下（用于把失败传导给托盘，见 run_task）
        self.captcha_blocked = False
        self.get_tasks_list()

    def get_pass_challenge(self):
        # 这两个请求用 DS1（web 盐）—— 2026-09-23 实测通过的调用就是这么签的；
        # 原先复用 self.headers 里初始化时算好的 DS2（空 body）未经验证，别混用。
        header = self.headers.copy()
        header["DS"] = tools.get_ds(web=False)
        req = http.get(url=setting.bbs_get_captcha, headers=header)
        data = req.json()
        if data["retcode"] != 0:
            return None
        captcha_result = captcha.bbs_captcha(data["data"]["gt"], data["data"]["challenge"])
        if captcha_result is not None:
            challenge = data["data"]["challenge"]
            seccode = None
            if isinstance(captcha_result, dict):
                validate = captcha_result["validate"]
                challenge = captcha_result["challenge"]
                seccode = str(captcha_result.get("seccode") or "").strip() or None
            else:
                validate = captcha_result

            check_req = http.post(url=setting.bbs_captcha_verify, headers=header,
                                  json={"geetest_challenge": challenge,
                                        "geetest_seccode": seccode or (validate + "|jordan"),
                                        "geetest_validate": validate})
            check = check_req.json()
            if check["retcode"] == 0:
                return check["data"]["challenge"]
        return None

    # 获取任务列表，用来判断打卡是否已完成
    def get_tasks_list(self, update=False):
        log.info("正在获取任务列表")
        header = self.headers.copy()
        header["DS"] = tools.get_ds(web=False)
        req = http.get(url=setting.bbs_tasks_list, params={"point_sn": "myb"}, headers=header)
        data = req.json()
        if "err" in data["message"] or data["retcode"] == -100:
            if not update and login.update_cookie_token():
                self.headers["cookie"] = login.get_stoken_cookie()
                return self.get_tasks_list(True)
            else:
                log.error("获取任务列表失败，stoken/cookie 可能已过期。")
                raise StokenError('Stoken expires')
        self.today_get_coins = data["data"]["can_get_points"]
        self.today_have_get_coins = data["data"]["already_received_points"]
        self.have_coins = data["data"]["total_points"]
        if self.today_get_coins == 0:
            self.task_do["sign"] = True
        else:
            mission_state = next((x for x in data["data"]["states"] if x["mission_id"] == 58), None)
            if mission_state is not None and mission_state["is_get_award"]:
                self.task_do["sign"] = True
        if self.today_get_coins != 0:
            log.info(f"今天可以获得 {self.today_get_coins} 个米游币")

    # 进行签到操作
    def signing(self):
        if self.task_do["sign"]:
            log.info("讨论区任务已经完成过了~")
            return
        log.info("正在签到......")
        header = self.headers.copy()
        captcha_blocked = False
        for forum in self.bbs_list:
            if captcha_blocked:
                break
            challenge = None
            for retry_count in range(2):
                # 真机 body 为紧凑 JSON；DS2 的 b= 必须与发送字节一致
                post_data = json.dumps({"gids": str(forum["id"])}, separators=(",", ":"))
                header["DS"] = tools.get_ds2("", post_data)
                req = http.post(url=setting.bbs_sign_url, data=post_data, headers=header)
                log.debug(req.text)
                data = req.json()
                if data["retcode"] == 1034:
                    challenge = self.get_pass_challenge()
                    if challenge is not None:
                        header["x-rpc-challenge"] = challenge
                    else:
                        # bbs_captcha 现在会走打码平台，或（未配平台时）走托盘人工接力；
                        # 走到这里说明这次没拿到 validate（未配置/托盘不在监听/用户取消或
                        # 超时/平台失败）。换板块再调 get_pass_challenge() 也拿不到新结果，
                        # 只会多打无用请求、加重风控，所以只提示一次并停止后续板块。
                        log.warning(
                            "社区签到触发验证码，本次社区签到未完成（游戏签到不受影响）。"
                            "请在米游社 App 里手动完成一次社区签到，或过一会儿再运行一次。")
                        captcha_blocked = True
                        self.captcha_blocked = True
                        break
                elif "err" not in data["message"] and data["retcode"] == 0:
                    log.info(str(forum["name"] + data["message"]))
                    wait()
                    break
                elif data["retcode"] == -100:
                    log.error("签到失败，你的 cookie 可能已过期，请重新设置 cookie。")
                    config.clear_stoken()
                    raise StokenError('Stoken expires')
                elif data["retcode"] == 1008:
                    log.info(str(forum["name"] + " 今日已打卡"))
                    break
                else:
                    log.error(f'未知错误：{req.text}')
            if challenge is not None:
                header.pop("x-rpc-challenge")

    def run_task(self):
        return_data = "米游社: "
        if self.task_do["sign"]:
            return_data += "\n" + f"今天已经全部完成了！\n" \
                                  f"一共获得 {self.today_have_get_coins} 个米游币\n目前有 {self.have_coins} 个米游币"
            log.info(f"今天已经全部完成了！一共获得 {self.today_have_get_coins} 个米游币，目前有 {self.have_coins} 个米游币")
            return return_data
        if self.bbs_config["checkin"]:
            self.signing()
            self.get_tasks_list()
        if self.captcha_blocked:
            # 必须进返回文本：main.classify_result 依据它对托盘报 CAPTCHA_TRIGGERED，
            # 否则会被「今天已经获得 …」里的「获得」误判为 SUCCESS（当天不补签、静默丢币）。
            return_data += "\n社区签到触发验证码，本次社区签到未完成（游戏签到不受影响）"
        return_data += "\n" + f"今天已经获得 {self.today_have_get_coins} 个米游币\n" \
                              f"还能获得 {self.today_get_coins} 个米游币\n目前有 {self.have_coins} 个米游币"
        log.info(f"今天已经获得 {self.today_have_get_coins} 个米游币，"
                 f"还能获得 {self.today_get_coins} 个米游币，目前有 {self.have_coins} 个米游币")
        wait()
        return return_data
