# 交接

- 下一步：在 Windows 跑 `py -3.12 -m unittest tests.test_connection_check -v`（含 1 条真实 pywin32 只读用例），再在选窗页和 `--tools` 本地工具各点一次「连接自检（只读）」，核对下方待验证项
- 记录时间：2026-12-21
- 分支与核对过的提交：feat/connection-selfcheck，基于 origin/main ab254a6；6dbea2e 首版，其后为独立审查修复
- 一行状态：代码已实现，合成测试和离屏界面测试通过；真实 Windows 未测
- 阻塞或待维护者决定：是否把「连接自检（只读）」任务放进正式任务列表（现只在诊断列表）；越界改了 tests/test_core.py（诊断任务列表）和 tests/test_platform_imports.py（NEEDS_PLATFORM）
- 已做改动：
  - src/connection_check.py：Snapshot（只含数字和固定取值）→ evaluate（纯函数）→ details / summary；collect 复用 config.game_window、OK 窗口/WGC 查询、estate_live.integrity；check_templates 按清单逐张校验、名称规则同 verify_release、对照审核摘要、清单外文件只作说明；show_dialog 可重新检测、复制摘要
  - src/windows.py：选窗页和本地工具加「连接自检（只读）」；关闭自检后重新计算 120 秒等待时限
  - src/tasks/ConnectionCheckTask.py + src/config.py：诊断列表新增只读任务，用 OK 现有截图取一帧；停止任务和程序退出异常照常抛出
- 独立审查后的修正（均先写回归测试并在 6dbea2e 上确认失败）：
  - 遮挡：命中助手自身进程的窗口忽略；只有他人置顶窗口判异常；他人非置顶窗口或未命中任何窗口只作参考
  - 权限：读不到游戏级别且助手未以管理员运行时判「可能异常」并给出以管理员运行的建议，总体结论不再写「未发现异常」
  - WGC：OK 返回假值（含旧系统的 None）即不启用 WGC，实时任务只接受 WGC，判异常
  - 枚举时单个窗口查询出错只跳过该行
- 已核实（合成）：9 项结论覆盖卡面 7 类异常；缩放与系统版本只作参考
- 跑过的检查：两套 venv 全量 1153 通过；负对照与定向变异全部测出；审查 repro.py 三项均已修正
- 待验证的假设（Windows）：GetClientRect 与 WGC 帧在各 DPI 下是否一致；非管理员读管理员进程令牌是否被拒；GetAncestor / WS_EX_TOPMOST 判定与多显示器、屏幕外时 WindowFromPoint 的返回；get_window_bounds 缩放值
- 等待的实机反馈：上述各项；`windows.py` 按钮与计时器重置在 Linux 无法导入测试
