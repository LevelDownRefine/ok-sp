# 交接

- 记录时间：2026-12-20
- 分支与核对过的提交：fix/training-cost-defaults，基于 origin/main 0bd9822
- 一行状态：代码、测试和文档已完成，等待维护者审查与 Windows CI。
- 下一步具体动作：维护者审查后合并；随后在 #40 中若独立历练改为多场，只需扩展 `RunPolicy.read`，`estimate` 会自动跟随。
- 阻塞或待维护者决定：
  - OK 首次加载就把全部默认值写入 `configs/<任务名>.json`，无法区分「玩家明确选了双倍」和「旧默认被自动保存」。本卡按「保留已保存值」处理，老用户的一键日常仍是双倍，授权状态不变。是否需要一次性提示由维护者决定。
  - 实际已扣精力目前只在每场结算核对中使用，没有单独的信息栏数字。本卡把预计上限放在独立的「历练预计消耗」一栏并注明不是实际扣除，未新增实际扣费展示。
- 已做改动：
  - training_run：两处默认单倍；新增 `CostEstimate` 与纯函数 `estimate(config, daily=)`，复用 `RunPolicy.read` 与 `allows` 计算有效场数；倍率和预算选项说明写明示例。
  - TrainingTask.run 开头、DailyUnifiedTask.build_modules 在任何输入前写入「历练预计消耗」；两处任务说明改为默认单倍。
  - 文档：unified-daily.md 历练行、combat.md 消耗段落。
  - 测试替身补齐 OK BaseTask 已有的 `config_description` 和 `info_set`（test_daily_flow_estate、test_reward_signin）。
- 已核实结论与证据路径：ok-script `ok/util/config.py` 的 `Config.verify_config` 只在键缺失、类型不符或校验失败时用默认值，已保存的合法值原样保留；本仓库这几个键没有 `validate_config`。
- 跑过的检查与结果：WSL 全量 `unittest discover -s tests` 通过（820 项，70 跳过）；新增和改动的测试在 origin/main 源码上 4 失败、23 错误。真实 OK `Config` 测试在 Windows CI 运行，本地用 ok-script 源码单独跑过，并对原双倍默认值做过反证。
- 待验证的假设：信息栏文字在 OK 界面中的换行与截断未在实机查看。
- 等待的实机反馈：无必需项；可顺带确认运行开始时信息栏显示的倍率和上限。
