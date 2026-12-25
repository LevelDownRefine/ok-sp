# 交接

两个适配器共用 SPInteraction.send_key，只接受默认短按 Esc，驱动沿用 60 毫秒。
调用会独立申请窗口租约，不能嵌套在已有租约内。
本地 unittest 通过 131 项，覆盖 framework_esc、core、platform_imports、child_session_runtime、
windows_startup_binding、windows_reconnect 和 child_input_stability。未实机发送按键。
合并后在 #349 替换 return_to_world_step，并将任务层输入检查的例外限制在基类的 Esc 调用。
