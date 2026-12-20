# 交接

- 记录时间：2026-12-20
- 分支与核对过的提交：fix/dispatch-pending，基于 origin/main 196235a；失败用例提交在前，修复提交在后。
- 一行状态：修复已完成并通过合成测试，等维护者复核记录处理逻辑。
- 下一步具体动作：维护者在卡下确认 `withdraw_unsent` 公共接口方案后合并；Windows 上补跑完整测试。
- 阻塞或待维护者决定：
  1. journal.py 新增公共方法 `ActionJournal.withdraw_unsent(token) -> bool`（见卡下方案）。
  2. 弹层续步在 `reserve_overlay_close` 之后、驱动之前失败时，仍保留 `overlay_close_attempted` 标记（原记录不属于本次创建，按卡要求不动）。该弹层之后不能再自动关闭，需人工核对，是否接受。
  3. 撤销本身失败（文件不可读、被替换、删除报错）时静默保留记录，不另写日志。
- 已做改动：
  - src/daily_flow/actions.py：`dispatch` 在 `journal.begin` 之后、`driver.send` 之前的租约、任务和时限检查外加 try；任何异常（含任务停止）只撤销本次 token 的记录，再原样抛出原异常。进入驱动后的逻辑不变。
  - src/daily_flow/journal.py：新增 `withdraw_unsent`，只删 token 一致、`uncertain` 为空、无 `updated_at`、无 `overlay_close_attempted` 的记录；不可读或不匹配返回 False；不碰旧版 estate-pending.txt；不经过 `confirm`。
  - tests/test_action_dispatch.py：16 个用例。
- 已核实结论与证据路径：证据等级为合成测试（临时目录、模拟时钟、计数驱动）。
- 跑过的检查与结果：
  - 新用例在旧 actions.py/journal.py 上：3 个派发用例失败（has_pending 仍为真），3 个 withdraw 单测因方法不存在报错，其余 10 个对照通过。
  - 修复后 `python -m unittest discover -s tests`（Linux/WSL）：688 个，3 个错误与主线基线相同（2 个 Win32 导入、1 个红藤默认配置），67 个跳过。
  - 未在 Windows 上运行。
- 待验证的假设：同一进程单飞租约下，读记录与删除之间不会有其他写入者。
- 值得保留的失败尝试：无。
- 等待的实机反馈：无，本改动不涉及界面识别。
