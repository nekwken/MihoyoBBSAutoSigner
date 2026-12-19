# MihoyoBBSTools（本地维护版）

本目录是 [Womsxd/MihoyoBBSTools](https://github.com/Womsxd/MihoyoBBSTools)（MIT）的**本地精简分支**，为 Windows 托盘程序 `MihoyoBBSAutoSigner` 提供签到引擎。
上游原始的部署/多用户/青龙/云函数文档已不再适用（可在 git 历史中查看）；本分支**不向上游提交 PR**。

## 入口与模块

入口只有 `main.py`：按顺序执行「米游社社区打卡 → 国服游戏签到 → 云游戏签到」，最后打印 `RESULT:` 并以退出码结束。

| 文件 | 职责 |
|---|---|
| `main.py` | 任务编排、异常隔离、结果分类（`StatusCode`）与 `RESULT:` 输出、`sys.exit` |
| `mihoyobbs.py` | 社区任务：任务状态、签到（DS2 + x6 盐）、验证码 `get_pass_challenge` / `verifyVerification` |
| `gamecheckin.py` | 国服游戏签到（崩坏2/3、未定、原神、星穹铁道、绝区零） |
| `cloudgames.py` | 云游戏钱包签到（云原神、云星铁、云绝区零） |
| `login.py` | 登录态辅助：stoken cookie、cookie_token/ltoken 续期（passport `app/exchange`） |
| `account.py` | 获取游戏绑定角色列表 |
| `captcha.py` | 验证码：可选打码平台 + 托盘人工接力（请求/结果/心跳文件） |
| `config.py` | 读取/保存 `config/config.yaml`、版本迁移、清理凭证 |
| `setting.py` | 接口地址、版本/盐、签到活动 ID 等常量 |
| `request.py` | httpx 客户端封装 + 传输层重试 |
| `push.py` | 上游的通知推送（本工具默认不使用） |
| `tools.py`、`loghelper.py`、`error.py` | 工具函数、日志、异常类型 |

目录里的 `docker_full/`、`kube/`、`Dockerfile*`、`flake.*`、`.github/` 等是上游遗留文件，本地入口不使用。

## 与上游的主要差异

- 适配米游社客户端 **2.114.0**：请求头版本、任务列表 `sapi` 路径、签到紧凑 JSON + DS2、游戏签到接口等。
- 精简：移除多账号/国际服/竞赛/网页活动/看帖/点赞/分享/云函数/Docker 等入口与任务；社区只剩打卡。
- 稳定性：传输层重试；单个游戏/模块异常不影响其它任务；`RESULT: SUCCESS / PARTIAL / FAILURE | 原因` + 退出码（0 成功、1 失败、2 部分失败、3 触发验证码）。
- **社区验证码人工接力**：`mihoyobbs.get_pass_challenge()` → `captcha.bbs_captcha()` → 未配置打码平台时走 `_solve_manual()`：
  托盘在监听（`config/captcha_watch.json` 心跳 <15s）则写 `captcha_request.json` 等 `captcha_result.json`，默认等 240s；
  拿到 `validate`（和可选 `seccode`）后调 `verifyVerification` 换 `x-rpc-challenge` 重试签到。拿不到时只提示一次并停止后续板块。
  `createVerification` 使用 `is_high=false`（否则给九宫格且本地解出的 validate 被服务端判过期）。
- **凭证续期**：游戏接口返回 -100（web `cookie_token` 过期）时，`login.update_cookie_token()` 用 stoken + mid 走 passport
  `account/ma-cn-session/app/exchange` 换新 `cookie_token` / `ltoken` 并写回四个 cookie 字段；
  任何刷新失败都保留 stoken，不再调用已弃用的 `getCookieAccountInfoBySToken`（返回 -464）。
- **验证码失败传导**：社区签到被验证码拦截时，`run_task()` 把失败原因写进返回文本，`main.classify_result()` 返回 `CAPTCHA_TRIGGERED`，
  避免被「今天已经获得 …」误判为成功。

## 配置

- 配置文件：`config/config.yaml`（缺失时从 `config/config.yaml.example` 复制；示例不含真实凭证）。
  可用环境变量 `AutoMihoyoBBS_config_path` 指向其它配置目录（测试/隔离用）。
- 账号：`account.cookie`（网页 cookie，含 cookie_token/ltoken 等）、`stoken`、`stuid`、`mid`。
- 设备：`device.id` / `fp` / `name` / `model`。
- 功能：`mihoyobbs.checkin` 与 `checkin_list`；`games.cn.<game>.checkin`；`cloud_games.cn.<game>.enable/token`。
- 验证码：`captcha.enable/type/api/key`（打码平台，可选）与 `manual_wait_sec`（人工等待，默认 240）。
- 详见 [config/README.md](config/README.md)。

## 运行

```powershell
pip install -r requirements.txt
python main.py
```

托盘程序会在每次签到时以子进程方式调用本引擎，并把自己的勾选写入 `config/config.yaml`。
单独运行引擎会真实请求接口；调试前先备份 `config/config.yaml`，不要在公开环境运行。
