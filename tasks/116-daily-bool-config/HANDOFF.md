# 交接

- 记录时间：2026-12-21
- 分支与核对过的提交：fix/daily-bool-config，基于 origin/main `d522055`
- 一行状态：授权与模块开关只认布尔值，下拉选择单独处理；仅合成测试，未实机
- 下一步具体动作：维护者审查后合并；#117 叠在本分支之上
- 阻塞或待维护者决定：
  - 某个模块开关格式无效时，本实现整轮拒绝（不只跳过该项），理由是 AGENTS.md「未知、冲突时停止输入」。如希望只跳过该项、其余照常，可再改
  - 下拉选择类配置按任务的 `config_type[key]['type'] == 'drop_down'` 识别，值在选项中即启用；没有下拉定义时字符串一律无效
- 已做改动：
  - `_enabled` 返回 True / False / None（无效）。未出现的键仍视为开启；下拉键只接受选项中的字符串；其余只接受 bool
  - `run`：授权非 True/False 时整轮 `not_authorized`，提示「自动执行授权设置无效」；授权为 True 但有无效开关时，同样整轮 `not_authorized`，提示列出项目名。两者都在查待核验记录和取租约之前
- 已核实结论与证据路径：
  - ok-script 3.0.26 `ok/util/config.py` `verify_config`：载入时值类型与默认值不同（`isinstance(current, type(default))`）即重置为默认值，不在 `default_config` 中的键被丢弃。开关默认值是 bool，界面 `SwitchEditor` 写入 `toggled(bool)`，所以原生界面只会写出真正的 bool
  - `自动执行授权` 不在一键日常的 `default_config` 中，原生配置文件里不会保留它；手动入口靠 `run()` 的 `setdefault(True)` 授权
  - 下拉键 `verify_config` 只检查是 str，不检查是否在选项中（选项校验由 `training_options.selected` 负责）
  - `ActionGateway` 的 `input_enabled` 原本就用 `is True`，所以 main 上授权为 1 时模块虽被调用，但真实输入会被网关拒绝
- 跑过的检查与结果：见 PR 说明（回归在 origin/main 上 42 个子用例按断言失败、0 错误；定向变异 11 个杀死 10 个，存活的 M1 与修复等价）
- 待验证的假设：无
- 等待的实机反馈：无需
