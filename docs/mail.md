# 邮件附件检查（只读）

[官方赠礼邮件公告](https://www.taptap.cn/moment/881624132939154920)只证明活动有邮件发放安排，不能证明任何帐号已经收到、读过或领完。[公开英文实拍](https://static.allthings.how/wp-content/uploads/2026/12/silver-palace-mailbox-reward-mails.webp)可见真正的 `Mail` 左上标题、左侧邮件列表、右侧 `Attachments` 标签、右下 `Claim`、左下 `Claim All` 与 `Delete Read`。剧情中的 `Sparrow Mail` 不是邮箱。公测入口图标和未读状态的实物证据不足，请手动打开邮箱。红点、按钮文字和已到账是不同证据，不互相推断。

运行 OK-SP 一次性任务「邮件附件检查（只读）」。它调用两次框架截图与本地 OCR；两次读数一致时才保留相应状态。同一个截图对象、画面中断、通用奖励遮挡、不同结果或不匹配的页都不报告确定状态。专用任务将标题、附件标题与两个按钮区域分别裁成四张独立小图后交给 OCR，并将读到的框换回整图坐标，左栏信件列表和右侧正文不会送入专用 OCR；模板仍用原帧检查。不会在结果显示信件正文、发送按键或点击，也绝不会删除邮件。识别/截图的一般异常只记录错误类型且不附图；原生停止或退出仍向任务控制器传播。通用整页 OCR 和诊断入口不是隐私遮罩模式，含私密信息时不要用全屏 OCR 或开启调试日志。四个裁区之外的弹层文字不会交给专用 OCR；没有覆盖所需锚点的未知弹层，仍需人工核对。

英文路径以 16:9 实拍布局为范围。单封和全部领取各自只报告按钮是否可见；另需本地已验证模板 `sp_mail_single_ready`、`sp_mail_single_done`、`sp_mail_all_ready` 才显示明确界面状态。选中邮件的已读/未读需 `sp_mail_selected` 与同排、唯一的 `sp_mail_read` 或 `sp_mail_unread`，后一模板不得使用通用红点。未提供符合规则的本地裁图就显示未知。中文保留旧本地附件区模板作为未核实候选，不把英文位置与按钮直接套到简中。复用原生导航/截屏/OCR 是软件实现手段，不提供发送真实游戏输入的途径。

云端单元测试：`python -m unittest discover`。Qt 独立合成窗口：`python -m tools.mail_synthetic_window`。开启离屏 OCR 自测：`QT_QPA_PLATFORM=offscreen python -m tools.mail_synthetic_window --smoke --with-ocr`（需 PySide6 Essentials、Tesseract、Pillow 与 NumPy）。只点此独立窗口：模拟单领、全领、奖励层遮挡与关闭，删除哨兵始终为零；初始页同时用真实窗口像素走四个生产裁区并识别两类按钮，奖励遮挡测试使用独立窗口全图。Tesseract 不是 Windows 生产 OnnxOCR，也不算实际游戏验证。
