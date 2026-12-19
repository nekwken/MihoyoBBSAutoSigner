# 米游社自动签到器 · MihoyoBBSAutoSigner

<p align="center">
  <img src="docs/assets/app-icon.png" width="128" alt="MihoyoBBSAutoSigner icon" />
</p>

<p align="center">
  <b>Windows 托盘工具</b> · 米游社 / 米哈游游戏辅助自动签到
</p>

<p align="center">
  <img src="docs/assets/readme-hero.png" alt="图标与设置界面" width="760" />
</p>

> **个人学习与自用。请遵守米哈游用户协议与当地法律。非官方项目。**

## 界面

<p align="center">
  <a href="docs/assets/ui-settings.png"><img src="docs/assets/ui-settings.png" width="366" alt="功能页（浅色）" /></a>
  <a href="docs/assets/ui-settings-dark.png"><img src="docs/assets/ui-settings-dark.png" width="366" alt="功能页（深色）" /></a>
</p>

<p align="center">
  <a href="docs/assets/ui-account.png"><img src="docs/assets/ui-account.png" width="366" alt="账号页（浅色）" /></a>
  <a href="docs/assets/ui-account-dark.png"><img src="docs/assets/ui-account-dark.png" width="366" alt="账号页（深色）" /></a>
</p>

（点图可看原尺寸）

## 功能

- 托盘常驻；双击打开设置；可配置关闭时最小化到托盘
- 设置界面为卡片式三页（功能 / 账号 / 关于），可切换浅色、深色或跟随系统
- 游戏与板块清单可拖动排序，用不到的板块可在「显示项目…」里隐藏
- 游戏签到：原神、崩坏：星穹铁道、绝区零、崩坏3、崩坏学院2、未定事件簿
- 社区打卡（米游币规则见下）
- **社区打卡验证码人工接力**：触发图形验证时自动弹出验证窗口，手动完成后继续签到
- 云游戏签到：云原神、云星穹铁道、云绝区零（凭证在签到时自动获取，无需手动抓包）
- 定时签到：滚轮选时 / 分并支持随机延迟；当天没签成功会在当天稍后（含重启后）补签，当天已签成功不重复执行
- 开机自启动；静默启动（勾选后启动不弹窗，再双击一次程序即可打开窗口）；可选启动后立即签到
- 短信验证码登录（触发 `-3101` 时弹出极验验证窗口）；账号区显示 UID 与米游社昵称
- 窗口大小可逐档缩放（70%~200%），缩放时窗口不重建、不闪屏；提示框居中于设置窗口
- 首次运行自动生成配置文件，无需手动复制
- 登录凭证（`cookie_token` / `ltoken`）过期时自动续期

## 米游币说明（2026-09 现状）

- 米游币现在**只有社区打卡**发放：首日 30 枚，连续签到满三天 40 枚、满五天 50 枚
- 点赞（2025-12）、分享（2026-03）、看帖（2026-03）的米游币奖励均已下线，因此本工具已移除点赞与分享
- 拿满当日米游币只需完成社区打卡

## 系统要求

- Windows 10 / 11 x64
- 下载的发布包已内置 Python 运行时与依赖，**无需安装 Python**
- 验证码窗口基于 WebView2；Windows 11 自带，Windows 10 如缺失请安装 Microsoft Edge WebView2 Runtime
- 需要能访问米游社 / 米哈游的公开接口

## 下载与安装

请到 [Releases](https://github.com/nekwken/MihoyoBBSAutoSigner/releases) 下载 `MihoyoBBSAutoSigner-win64.zip`（含编译好的 exe、引擎与内置运行环境）。

解压后运行：

```text
MihoyoBBSAutoSigner/
├── MihoyoBBSAutoSigner.exe    # 托盘程序
├── engine/MihoyoBBSTools/     # 签到引擎
├── runtime/                   # 内置 Python 运行时（免安装）
├── assets/                    # 图标与验证码组件脚本
├── README.md
├── SECURITY.md
├── LICENSE
└── 使用说明.txt
```

首次使用：

1. 运行 `MihoyoBBSAutoSigner.exe`（首次会自动生成 `engine/MihoyoBBSTools/config/config.yaml`）
2. 托盘图标 → 设置 → 「账号」页短信登录
3. 「功能」页勾选游戏签到 / 社区打卡 / 云游戏签到 → 保存 → 立即签到或等待定时

升级时解压覆盖到原目录即可；发布包不携带 `config.yaml` / `tray_config.json`，不会覆盖已有的登录态与设置。

## 验证码说明

社区打卡偶尔会触发极验图形验证（`retcode 1034`）。此时托盘会弹出「米游社 · 图形验证」窗口：

- 在窗口里完成验证（通常是一道滑块题），完成后会自动继续签到；
- 约 3 分钟内未完成则本次仅跳过社区打卡，游戏签到照常进行；
- 这一步由人完成，不保证每次都能触发；若没有弹窗，通常是本次未触发验证码。

高级用法：引擎配置 `engine/MihoyoBBSTools/config/config.yaml` 的 `captcha` 段可配置打码平台（`enable` / `type` / `api` / `key`，默认关闭）。不配置也能正常使用上面的手动窗口。

## 数据与配置

程序目录下的这些文件由程序自动生成/维护，均含本地数据，**请勿提交或分享**：

| 文件 | 内容 |
|---|---|
| `tray_config.json` | 界面与功能勾选、定时、设备身份、上次运行状态等 |
| `tray.log` | 运行日志 |
| `engine/MihoyoBBSTools/config/config.yaml` | 账号 cookie / stoken / mid、设备、签到开关等（含明文凭证） |

- 在「账号」页退出登录并清除数据会清空账号、云游戏凭证与运行日志；
- 详细配置项见 `engine/MihoyoBBSTools/config/README.md` 与 `config.yaml.example`；
- 请勿把上述文件、日志或截图中的账号信息发到 Issue / 讨论区。

## 从源码运行

```powershell
git clone https://github.com/nekwken/MihoyoBBSAutoSigner.git
cd MihoyoBBSAutoSigner
python -m pip install -r TrayApp/requirements.txt
python -m pip install -r engine/MihoyoBBSTools/requirements.txt
cd TrayApp
python main.py
```

需要 Python 3.11+（本仓库在 3.13 上开发）。源码模式使用 `TrayApp/tray_config.json` 与 `TrayApp/tray.log`，引擎目录为 `../engine/MihoyoBBSTools`。

## 目录结构

```text
MihoyoBBSAutoSigner/
├── TrayApp/                    # 托盘 UI、调度与登录（Python / Tkinter）
│   ├── README.md               # 模块职责与引擎接口
│   ├── DESIGN.md               # 界面与窗口实现约定
│   ├── OSS_PREP.md             # 发布检查清单
│   └── tools/                  # 打包脚本
├── engine/MihoyoBBSTools/      # 签到引擎（本地维护版）
├── docs/assets/                # README 截图与图标
├── README.md
├── SECURITY.md
└── LICENSE
```

签到逻辑由 `engine/MihoyoBBSTools/main.py` 在子进程中执行；账号信息写入引擎的 `config/config.yaml`。

## 引擎说明

`engine/MihoyoBBSTools` 基于开源项目 [Womsxd/MihoyoBBSTools](https://github.com/Womsxd/MihoyoBBSTools)（MIT）并包含本项目为适配当前客户端所做的本地修改（版本号、接口路径、请求头、结果输出、凭证续期与验证码接力等）。**不向原仓库提交 PR。**

## 免责声明

1. 仅限用户**自有账号**
2. 不鼓励多开、刷号、商业滥用
3. 接口变更导致失效属预期
4. **非米哈游官方项目**；使用风险自负

## 致谢

- [Womsxd/MihoyoBBSTools](https://github.com/Womsxd/MihoyoBBSTools) — 开源签到引擎（MIT）

## License

MIT，见 [LICENSE](LICENSE)。
