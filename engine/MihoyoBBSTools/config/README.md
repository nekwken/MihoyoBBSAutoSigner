# 引擎配置说明

引擎读取同目录的 `config.yaml`（单用户）。文件缺失时，托盘会从 `config.yaml.example` 生成；示例里所有凭证为空。

- 该文件包含**明文** cookie / stoken / mid，已被 `.gitignore` 排除，**不要提交、不要外发**。
- 环境变量 `AutoMihoyoBBS_config_path` 可把配置目录指到别处（测试隔离用）。
- 通常不需要手改：设置窗的「功能」「账号」页保存后会由托盘写入对应字段；手改时保持 YAML 结构。

## 字段一览

| 字段 | 说明 |
|---|---|
| `enable` | 引擎总开关 |
| `version` | 配置结构版本（当前 15，由 `config.py` 自动迁移） |
| `push` | 上游推送配置，托盘不使用（保留空字符串） |
| `account.cookie` | 网页 cookie（`ltuid` / `cookie_token` / `ltoken` 等），游戏签到用 |
| `account.stoken` / `stuid` / `mid` | 米游社 stoken 与账号标识（社区打卡、角色查询、凭证续期用） |
| `device.name/model/id/fp` | 设备身份，由托盘生成并写入 |
| `mihoyobbs.enable` / `checkin` | 是否启用社区模块 / 是否打卡 |
| `mihoyobbs.checkin_list` | 社区打卡板块 id 列表（见下表） |
| `games.cn.enable` | 是否启用国服游戏签到 |
| `games.cn.<game>.checkin` | 单个游戏开关：`genshin`、`honkai2`、`honkai3rd`、`tears_of_themis`、`honkai_sr`、`zzz` |
| `games.cn.<game>.black_list` | 跳过指定角色 UID（字符串列表） |
| `games.cn.retries` | 游戏签到重试次数（默认 3） |
| `cloud_games.cn.enable` / `<game>.enable` / `<game>.token` | 云游戏签到开关与凭证（`genshin`、`honkai_sr`、`zzz`）；token 由托盘在签到时自动刷新，通常不需要手填 |
| `captcha.enable` / `type` / `api` / `key` | 可选打码平台（`rrocr` / `yescaptcha`，默认关闭） |
| `captcha.manual_wait_sec` | 托盘人工过验证码等待秒数（默认 240；托盘求解上限 180s） |

### 社区板块 id

| id | 板块 | id | 板块 |
|---|---|---|---|
| 1 | 崩坏3 | 2 | 原神 |
| 3 | 崩坏学园2 | 4 | 未定事件簿 |
| 5 | 大别野 | 6 | 崩坏：星穹铁道 |
| 8 | 绝区零 | 9 | 因缘精灵 |
| 10 | 星布谷地 | | |

## 凭证与续期

- 社区任务使用 stoken cookie（`stuid;stoken;mid`）；游戏签到使用 `account.cookie` 里的 web cookie。
- `cookie_token` / `ltoken` 过期时，引擎通过 passport `app/exchange` 用 stoken 换新并写回 `account.cookie`；失败只记录、不删除 stoken。
- 登录失效时可在设置窗「账号」页重新短信登录；「退出登录并清除数据」会清空账号、云游戏凭证与日志。
- 验证码人工接力依赖 `config/` 下的三个握手文件：`captcha_watch.json`（托盘心跳）、`captcha_request.json`（引擎请求）、`captcha_result.json`（托盘结果）；正常流程结束后前两者会被清理，不要手动创建。
