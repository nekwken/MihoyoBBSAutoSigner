# TrayApp — 托盘程序模块

米游社自动签到器的 Windows 托盘外壳：Tk 设置界面、pystray 托盘、定时调度、引擎子进程调用、短信登录与验证码窗口。
面向使用者的功能与安装说明见仓库根 [README.md](../README.md)。

## 模块职责

| 文件 | 职责 |
|---|---|
| `main.py` | 入口：全局单实例互斥、重复启动写 `show_request.flag`、创建 Tk 前声明 DPI 感知 |
| `tray_app.py` | 托盘菜单与主循环；持有 `TrayConfig`；起调度线程、验证码桥线程；运行签到（后台线程） |
| `settings_ui.py` | 设置窗（功能 / 账号 / 关于三页）、自绘对话框、日志窗、遮罩与缩放 |
| `widgets.py` | 自绘控件：`PillSwitch`、`TabBar`、`WheelPicker`、`RoundedSelect`、`ReorderList`、`ScrollPage`、`ProgressPill` 等 |
| `theme.py` | 浅/深色调色板、标题栏配色、窗口圆角；Mica 默认关闭（见 DESIGN） |
| `dpi.py` | DPI 感知、`px()` 缩放、显示器/工作区探测、密度与用户缩放 |
| `app_config.py` | `APP_VERSION`、`TrayConfig` 读写、`HOME` / 引擎目录 / 配置路径解析、默认值 |
| `scheduler.py` | 调度线程（20s tick）：到点触发、当天补签、当天已成功不重复、随机延迟 |
| `runner.py` | 把托盘配置写入引擎 `config.yaml`；启动引擎子进程；把 `RESULT:` 输出归类为成功/失败摘要 |
| `account_store.py`、`stoken_login.py` | 登录态读取、短信登录、stoken → cookie_token/ltoken 兑换、云游戏凭证获取与写入 |
| `aigis_solver.py` | 登录触发 `-3101` 时弹出的极验四代（aigis）窗口 |
| `gt3_solver.py`、`captcha_bridge.py` | 社区打卡触发 1034 时：托盘侧心跳/请求应答桥 + 极验三代窗口 |
| `device_identity.py`、`autostart.py`、`make_icon.py` | 设备身份、开机自启注册表、图标生成 |
| `assets/` | `icon.*`、`gt4.js`（四代）、`gt.0.5.2.js`（三代）；求解器从 `HOME/assets` 读取，缺失才会联网下载 |
| `tools/` | `build_release_package.py` 发布构建；`bundle_runtime.py` 内置运行时；`make_readme_assets.py` 截图 |
| `test_*.py` | 离线回归脚本（见根 README 的「测试」） |

## 配置与路径

`app_config.py` 在导入时确定路径：

- `HOME`：冻结版是 exe 所在目录（若目录名为 `dist` 则取上一级）；源码模式是 `TrayApp/`。
  `tray_config.json`、`tray.log`、`show_request.flag`、`assets/` 都在 `HOME` 下。
- `BBS_ROOT`：从 exe 目录/`HOME` 向上最多 6 层找 `MihoyoBBSTools/` 或 `engine/MihoyoBBSTools/`（要求有 `main.py` 和 `config/`）。
  源码模式 → 上一级 `MihoyoBBSTools/`；发布版 → 同级 `engine/MihoyoBBSTools/`。
- 引擎配置：`BBS_ROOT/config/config.yaml`（缺失时从 `config.yaml.example` 或内置模板生成）。

账号凭证在引擎 `config.yaml` 中为明文（`cookie` / `stoken` / `mid`），`tray_config.json` 也含设备身份与云游戏 token 缓存；这些文件被 `.gitignore` 排除，不要提交或外发。

## 引擎调用

`runner.run_checkin(cfg)`：

1. `apply_features(cfg)` 把功能开关、板块列表、游戏勾选、设备等写回引擎 `config.yaml`（保留 `account` 与未知段）；
2. 按需刷新云游戏凭证（`refresh_cloud_tokens`）；
3. 启动引擎子进程（超时 420s）。冻结版优先用 `HOME/runtime/python.exe`，通过
   `python -c "sys.path.insert(0, 引擎目录); runpy.run_path(main.py, run_name='__main__')"` 启动，
   绕开嵌入式 Python 的隔离模式（`python313._pth`）；源码模式用系统 Python；
4. 读取 stdout，按 `RESULT: SUCCESS / PARTIAL / FAILURE` 及关键词生成 `(ok, summary)`，写入 `last_run`、`last_ok_run`（仅成功）、`last_status`。

引擎退出码：0 成功、1 失败、2 部分失败、3 触发验证码（`CAPTCHA_TRIGGERED`）。

## 验证码接力（社区签到 1034）

1. 引擎 `mihoyobbs.signing()` 收到 1034 → `captcha.bbs_captcha()` → 未配置打码平台时走 `captcha._solve_manual()`；
2. `_solve_manual` 先检查 `captcha_watch.json` 是否新鲜（<15s，托盘桥每 5s 刷新）；不是则立刻返回 None（行为与没有桥一致）；
3. 是则写 `captcha_request.json`（`id/gt/challenge/kind/created`），轮询同目录 `captcha_result.json`，默认最多等 240s；
4. `captcha_bridge` 读到请求 → `gt3_solver.solve_gt3_in_window()` 起本地 HTTP 服务 + 独立进程 webview 窗口（最多 180s，单一总预算）→ 写回 `{id, validate, challenge, seccode?}`；
5. 引擎用 `verifyVerification` 换 `x-rpc-challenge`，带它重试 `signIn`。拿不到 validate 时只提示一次并停止后续板块，`run_task` 把失败并入返回文本 → 托盘报失败、不写 `last_ok_run`。

握手文件与 `config.yaml` 同目录（`BBS_ROOT/config/`）。`gt3_solver` 的父矩形由设置窗在 Tk 主线程通过 `set_parent_rect()` 写入；桥线程不直接调用 Tk。

登录侧的 `-3101` 走 `aigis_solver`（四代，`gt4.js`），与社区打卡的三代链路是两套协议，不要混用。

## 运行与打包

```powershell
# 源码运行（在 TrayApp 目录，需 Python 3.11+）
pip install -r requirements.txt
python main.py

# 仅构建开发版 exe（build.ps1 里的 Python 路径是本机常量）
.\build.ps1
```

正式发布包用 `python tools\build_release_package.py` 构建（从发布树构建，输出到 `E:\mihoyo-local\out`，内含 exe + engine + runtime + 文档）。
新增 TrayApp 模块时，务必把文件名加入该脚本的同步清单，否则发布版会因缺模块启动即崩。

## 约定与坑

- 界面/窗口/DPI 改动前先读 [DESIGN.md](DESIGN.md)（尤其是「不要在排版路径里调用 `wm resizable`」）。
- 发布前检查见 [OSS_PREP.md](OSS_PREP.md)。
- 测试脚本会隔离配置与日志（`app_config.CONFIG_PATH` / `LOG_PATH` 必须在使用前设置）；改测试时保持隔离，别写真实 `tray_config.json` / `tray.log`。
- 历史遗留文件 `tools/prepare_oss_tree.py`、`config/config.yaml.example` 已不参与现行流程，不要使用。
