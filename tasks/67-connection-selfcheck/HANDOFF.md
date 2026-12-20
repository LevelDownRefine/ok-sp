# 交接

- 下一步：在 Windows 跑 `py -3.12 -m unittest tests.test_connection_check -v`（含 1 条真实 pywin32 只读用例），再在选窗页和 `--tools` 本地工具各点一次「连接自检（只读）」，对照下表核实
- 记录时间：2026-12-21
- 分支与核对过的提交：feat/connection-selfcheck，基于 origin/main ab254a6
- 一行状态：代码已实现，合成测试和离屏界面测试通过；真实 Windows 未测
- 阻塞或待维护者决定：是否把「连接自检（只读）」任务也放进正式任务列表（目前只在诊断列表，正式列表改动会影响 test_distribution 的固定顺序）
- 已做改动：
  - src/connection_check.py：Snapshot（只含数字和固定取值）→ evaluate（纯函数）→ details / summary；collect 复用 config.game_window、OK find_all_visible_windows / get_window_bounds / windows_graphics_available、estate_live.integrity；check_templates 按 assets/templates.sha256 逐张校验并对照 tools/verify_release.TEMPLATE_MANIFEST；show_dialog 提供「重新检测」「复制摘要」
  - src/windows.py：选窗页和本地工具都加「连接自检（只读）」按钮；对话框模态期间原有轮询暂停
  - src/tasks/ConnectionCheckTask.py + src/config.py：诊断列表新增只读任务，用 OK 现有截图取一帧，只把宽高和后端名交给判定
  - docs/offline.md：使用说明
- 已核实结论（合成）：9 项结论覆盖卡面 7 类异常；未找到窗口或多候选时，依赖窗口的项一律「未检查」；缩放与系统版本固定为「参考」，不会判异常；遮挡抽查与输入前检查同用 WindowFromPoint(点) != hwnd
- 跑过的检查：两套 venv 全量 1149 通过；负对照（origin/main 源码 + 新测试）失败；20 个定向变异全部被测出
- 待验证的假设（Windows）：GetClientRect 与 WGC 帧在各 DPI 下是否一致；游戏以更高权限运行时 find_all_visible_windows 能否列出窗口；get_window_bounds 的缩放值；19041 以下系统 WGC 返回 None 时显示「未知」
- 等待的实机反馈：上述四点；遮挡抽查在多显示器、窗口部分在屏幕外时的表现
