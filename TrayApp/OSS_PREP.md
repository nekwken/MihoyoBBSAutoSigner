# 发布检查清单

适用于 `publish/MihoyoBBSAutoSigner/`（GitHub 发布仓库）。日常开发工作区里的发布树是它的工作副本。

## 仓库与产物

- 公开仓库只包含：`TrayApp/`、`engine/MihoyoBBSTools/`、`docs/assets/`、README / SECURITY / LICENSE / 本文档。
- 不进入发布树：`research_captcha/`、`research_ui/`、`extracted/`、`out/`、`.mimosa/`、`.nodekb/`、构建缓存。
- 构建输出由 `TrayApp/tools/build_release_package.py` 的 `OUT` 指定（在仓库外，例如作者本机 `E:\mihoyo-local\out`）：
  `MihoyoBBSAutoSigner/`（stage）+ `MihoyoBBSAutoSigner-win64.zip`。
- 发布包必须**不带** `config.yaml`、`tray_config.json`、`tray.log`（用户首次运行自动生成，升级不覆盖）。

## 发版前

- [ ] 工作区相关仓库干净；没有把在途改动混进发布提交。
- [ ] 所有离线回归通过（见根 README「测试」）：调度、结果解析、验证码桥、三代求解、登录续期等。
- [ ] `TrayApp/app_config.py` 的 `APP_VERSION` 已更新为目标版本号（当前唯一版本号来源）。
- [ ] 引擎改动已手动同步到 `publish/MihoyoBBSAutoSigner/engine/MihoyoBBSTools/`（构建脚本不会同步引擎）。
- [ ] 文档同步：公开 README、`TrayApp/README.md`、`TrayApp/DESIGN.md`、引擎 README / config 说明；界面有变化时重新生成截图。
- [ ] 运行 `python TrayApp/tools/build_release_package.py`，确认脚本输出 `bundled runtime ok` 与 zip 大小正常。
- [ ] 从构建出的 exe 的 PYZ 里核对 `app_config` 版本号，并确认含 `captcha_bridge` / `gt3_solver` 等新模块。
- [ ] 核对 zip 内容：exe、`engine/`、`runtime/`、`assets/gt4.js`、`assets/gt.0.5.2.js`、文档；无 `config.yaml` / `tray_config.json` / `tray.log`。
- [ ] 凭证扫描：仓库与 zip 里没有真实 stoken / cookie_token / device_id / 昵称 / 本机路径。
- [ ] 冒烟测试：把 stage 复制到临时目录，写入 `silent_launch=true`、`schedule_enabled=false`、假设备身份的 `tray_config.json` 后启动，确认进程活着、配置与日志落在该目录、`captcha_watch.json` 心跳刷新；结束后停掉临时实例（不要用真实账号触发签到）。

## 发布

```powershell
cd publish/MihoyoBBSAutoSigner
git status
git add <改动文件...>
git commit -m "release: vX.Y.Z"
git tag -a vX.Y.Z -m "vX.Y.Z 米游社自动签到器"
git push origin main
git push origin vX.Y.Z
gh release create vX.Y.Z "<OUT>/MihoyoBBSAutoSigner-win64.zip" --repo nekwken/MihoyoBBSAutoSigner --title "vX.Y.Z 米游社自动签到器" --notes-file <notes.md> --latest
gh release view vX.Y.Z --repo nekwken/MihoyoBBSAutoSigner --json tagName,isPrerelease,assets
```

- 提交/推送前先 `git fetch origin`，确认远端没有别人（或自己在网页上）改过 README。
- 不要向引擎的上游 `Womsxd/MihoyoBBSTools` 推送本地补丁；开发根仓库没有 remote。

## 发版后：更新独立安装的日用版

若本机另有独立安装的日用目录（如 `F:\MihoyoBBSAutoSigner`）：

1. 退出正在运行的实例（托盘右键退出，或结束该路径下的进程）。
2. 用 stage 覆盖程序文件（exe / engine / runtime / assets / 文档），**保留** `tray_config.json`、`tray.log`、`engine\MihoyoBBSTools\config\config.yaml`；覆盖前后比对这三个文件的哈希。
3. 启动新 exe，核对进程路径、exe 内版本号、`captcha_watch.json` 心跳；确认 `last_ok_run` 等状态未被改动。

## 凭证与安全

- 绝不提交：`TrayApp/tray_config.json`、`TrayApp/tray.log`、`MihoyoBBSTools/config/config.yaml`、`*.har`、`private_*.json`、`_cloud_acq.json`、任何 `stoken` / `cookie_token` / `device_id` 真实值。
- 截图用示例数据（UID 123456789 / 昵称 旅行者），不要暴露真实 UID、昵称、本机路径。
- 日志/Issue 里不粘贴 cookie、stoken、ltoken、cookie_token；详见根 [SECURITY.md](../SECURITY.md)。
