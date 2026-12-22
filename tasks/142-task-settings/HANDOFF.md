# 交接

- 记录时间：2026-12-22
- 分支与核对过的提交：feat/task-settings-142，基于 main 146baf7；提交见 PR。
- 一行状态：离线可做的验收项已完成（离屏界面测试 + 合成测试）；Windows 缩放截图、桌面测试包和 Windows 回归未做。
- 下一步具体动作：维护者或有 Windows 的贡献者在 100%/125%/150%/175% 缩放下打开六个任务各截一张（至少一张展开），跑 Windows 回归；实机核对一键日常 4 场以上续战和默认开启的格挡/闪避。
- 阻塞或待维护者决定：
  - 一键日常预算迁移按升级当时保存的倍率折算；之后用户自行改倍率时按新倍率和预算计算（例如旧双倍 3 场 180 → 预算 180，改单倍后最多 6 场）。
  - 闪避键名改为「Shift 闪避（时缓中央闪避提示）」并迁移旧值；格挡、普攻、锁敌等键名未改。旅馆沿用独立键「Shift 闪避（时缓中央提示）」。
  - GameEstateTask 类保留但不注册；子会话 TITLE_ENTRY_TASKS 中的 AutoEstateTask 未改（文件边界外）。
- 已做改动：
  - src/task_settings.py：arrange 排版（常用 → 高级设置 → 高级项），load 先读原始 json 再迁移，install 给 OK 表单补悬停提示和不落盘的展开开关（▸/▾）。
  - src/config.py MANUAL_TASKS 六项；main.py register_tasks / resolve_task_args（2、5 拒绝，3/4/6/7/8 与旧全名换类名）。
  - 一键日常：「自动历练」开关；RunPolicy(daily) 只按预算；TrainingReceipt.limit_reached 区分正常停下；迁移见 training_run.migrate_daily、training_options.migrate_daily。
  - 战斗默认：普攻/格挡/闪避开，锁敌/无计时/Q/E 关；侦探行令默认开。
- 已核实结论与证据路径：tests/test_task_settings.py、tests/test_daily_training_budget.py、tests/test_combat_defaults.py 及更新的既有用例。
- 跑过的检查与结果：WSL venv-ok 与纯 NumPy venv 全量 unittest 通过；负对照（origin/main src）120 项全部以断言失败；25 个消费与迁移变异全部被杀。
- 待验证的假设：OK 计划任务在 schedule_index_sync 下的实际改写行为、Windows 缩放截断、深色模式对齐只在离屏浅色下看过布局（无中文字体）。
- 等待的实机反馈：一键日常超过 3 场的真实余额核对；默认开启格挡/闪避在历练与日常中的实战效果。
