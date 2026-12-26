# 交接

普通桌面注册 SPInteraction，旧交互名称由 OK 自动回退。诊断模式仍只读。
框架短按、点击、滚动独立申请窗口租约，不能嵌套在已有租约内。子会话只接入 Esc。
旧任务仍按需创建 LiveInput 或 EstateInput，保留原有悬停、复核与战斗输入。
测试见 tests/test_framework_esc.py，模拟窗口与系统消息，未实机发送按键。
合并后在 #349 替换 return_to_world_step，并将任务层输入检查的例外限制在基类的 Esc 调用。
移除 LiveInput 的后台分支，后台战斗复用 SPInteraction。388 项测试中 387 通过，1 跳过。管理员 GUI 已启动，后台战斗未实机验证。
修复停止提示归类，去掉后台战斗每帧重复的任务检查。停止原因和输入相关测试 172 项通过。
