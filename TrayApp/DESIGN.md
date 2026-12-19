# DESIGN — 界面设计与实现约定

当前设置窗是卡片式三页（功能 / 账号 / 关于），浅色 / 深色 / 跟随系统。
本文件记录**为什么这样实现**，改 UI 前先看「不可破坏的约定」。实现细节以 `theme.py`、`widgets.py`、`settings_ui.py` 为准。

## 视觉语言

- 调色板在 `theme.py` 的 `LIGHT` / `DARK`：`panel`、`card`、`line`、`text`、`muted`、`accent`、`danger`、`warn`、`entry_bg` 等语义键；控件只引用语义键，不写死颜色。
  浅色主文字 `#1F2937`、强调色 `#2563EB`；深色主文字 `#E5E7EB`、卡片 `#2A2A31`、次要文字 `#A9B0BD`。
- 字体统一 `Microsoft YaHei UI`（`widgets.ui_font()`），日志窗等宽字体。
- 页面由直角圆角描边卡片（`RoundedCard`）分组；卡片内标签必须用 `Card.TLabel` / `CardMuted.TLabel`（用页面底色的标签会在卡片上留下深色底块）。
- 自绘控件（`widgets.py`）：`PillSwitch`（Windows 设置风格药丸开关，PIL 4× 超采样 + 预渲染帧 + `timeBeginPeriod` 保证帧率）、`TabBar`（标签下划线滑动 + 非阻塞切页）、`WheelPicker`（iOS 风格时间滚轮）、`RoundedSelect`（不透明圆角弹层，Win32 `SetWindowRgn` 裁圆角）、`ReorderList`（拖动排序）、`ScrollPage`（仅内容装不下时出现细滚动条）、`ProgressPill`（签到中进度条）。
- 默认窗口尺寸由内容与可用工作区共同决定：宽度优先，高度跟随；正常分辨率下内容完整可见、不出现滚动条；只有窗口被压小或高缩放/小屏装不下时才滚动。

## DPI 与排版

- 必须在创建任何 Tk 窗口之前调用 `dpi.enable_dpi_awareness()`（`SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)`）；否则高分屏整窗被位图拉伸、字体发虚。
- 所有间距/尺寸走 `px()`（设计稿像素 × 物理 DPI × 密度 × 用户缩放），字号走 `ui_font()`（点值，Tk 自己按 DPI 放大，**不能**再乘一次 DPI）。
- 密度阶梯用于「先收紧排版、再滚动兜底」；`ui_scale` 是用户档位（`settings_ui.SCALE_CHOICES` 70%…200%，按钮逐档缩放，不用拖边框）。
- 跨屏：`dpi.monitor_dpi()` 枚举显示器判断窗口是否同时压在两块 **DPI 不同** 的显示器上；只有稳定落在单块屏上（迟滞 0.3s、冷却 1.5s、防重入）才重排一次。横跨两屏不重排，避免 96↔144 DPI 反复重建卡死。`monitor_work_area()` 用所在显示器的工作区，不能依赖 Tk 的主屏尺寸。

## 不可破坏的约定（都是踩出来的）

1. **`wm resizable(True, True)` 只在 `__init__` 的 `withdraw()` 之后调用一次。**
   Tk 在 Windows 上用「销毁并重建顶层窗口」实现 `wm resizable`；放在排版路径里，每次缩放/重排窗口都会真的消失再出现（句柄变化、闪白）。
2. **禁止用 `resizable(False, False)` 锁窗口。**
   它让 Tk 报「最小=最大=当前尺寸」，在 144 DPI 副屏上拖标题栏时系统每一步把窗口钳小 6px，一路缩到下限，而且每次钳制都整窗重绘（「越拖越窄 + 很卡」同源）。
   现在用 Win32 标准做法：映射后去掉 `WS_THICKFRAME` / `WS_MAXIMIZEBOX`（`_remove_thick_frame`），保留最小化按钮；`wm_aspect` 也不要用。
3. **不要用尺寸守卫回调把窗口拉回。** 它会和跨屏时的系统 DPI 微调互掐，`test_dual_real.py` 曾直接卡死。
   `WM_NCHITTEST` 子类化是失败方案（ctypes 未设 restype/argtypes 会截断 64 位函数指针、把窗口打崩），代码里只留作说明，不启用。
4. **`pack_propagate(False)` / `grid_propagate(False)` 留在 root 上**：窗口尺寸只由 `_apply_layout` 决定，否则子控件请求尺寸的微小变化会在每次移动时把窗口拖窄。
5. **`WM_SETREDRAW(1)` 只能对可见且未最小化的窗口发。** 对隐藏窗口发 `WM_SETREDRAW(TRUE)` 会把它变可见（微软文档 + 实测），破坏静默启动与遮罩判定。`_resize_no_erase` 只在可见普通窗口冻结重绘，改完用 `RedrawWindow` 同步重绘。
6. **重排全程必须盖着模糊遮罩**：`_mask_paint()` 在贴遮罩后 / 重建后 / 改尺寸后真正处理重绘；`_rebuild_ui` 结尾把遮罩抬回顶层（嵌套重建会把新控件压在遮罩上面）。`_force_repaint` 用 `InvalidateRect(..., False)`（True 会擦背景 → 闪白）。
7. **独立覆盖层方案已否决**：改尺寸后系统会把主窗抬到覆盖层之上约 260ms；非置顶时 owner 也不保证在上。继续用窗口内遮罩。
8. **Mica 颜色键透明默认关闭**（`theme.MICA_ENABLED=False`）：键色残留是圆角碎块/深色底块的来源。窗口圆角用 DWM `DWMWA_WINDOW_CORNER_PREFERENCE`；标题栏用 `DWMWA_CAPTION_COLOR` 显式同色并在显示后 + `SWP_FRAMECHANGED` 重套（只设 `IMMERSIVE_DARK_MODE` 在已显示窗口上常不生效）。`apply_window_style` 要在窗口实体化（`update_idletasks`）之后调用。
9. **遮罩 Label 是 `_float_wins` 里的浮层**，`_chrome_height()` 必须跳过它，否则会被算进固定框架高度，窗口被撑到屏幕上限。
10. **首次打开也有模糊封面**：启动时 `_warmup_snapshot()` 用 `alpha=0` 隐形映射一次窗口，`PrintWindow` 抓图后收回；任务栏还原走 `<Map>` 回调而不是 `show_now()`，两者都要盖遮罩，已经打开时再点托盘则只置前、不盖。
11. **快照/取证的坑**：`ImageGrab.grab` 抓副屏要 `all_screens=True`（且按 `(x,y,w,h)` 传，不是 bbox）；`PrintWindow` 抓 Tk 偶有黑白假块，像素结论要配合真实截屏；「裸露帧」必须与参考图求差，不能只靠边缘能量（否则会把背后别的窗口当成应用窗口）。ctypes 调用一律用独立 `WinDLL(...)` 实例，别设全局 `windll.user32.argtypes`（会污染 `dpi.py` 的跨屏判定）。

## 验证

- `research_ui/test_settings_runtime.py`、`test_taskbar_restore_mask.py`：设置窗运行态/遮罩回归（真实 Tk，不可见窗口）。
- `research_ui/test_switch.py`、`test_reflow_geometry.py`、`test_layout_matrix.py`、`test_dpi_dual.py`、`test_dual_real.py`（需双屏且 DPI 不同）、`verify_mask_three.py` 等。
- 这些脚本会短暂创建窗口或操作桌面；不要在主屏上无人值守运行，也不要写真实 `tray_config.json` / `tray.log`。
