# 活动签到（只读）

运营方[开幕签到公告](https://www.taptap.cn/moment/881292019828261222?group_id=955839)：登录并解锁「城中大事」后可参加，七日奖励含审视弹×10。这是活动条件，不是当天已签、可领或到账的证据。[公测英文页面截图](https://static.allthings.how/wp-content/uploads/2026/12/silver-palace-opening-sign-in-judgement-shots.webp)可见活动列表、右侧活动正文、七个日格和不同的按钮。左栏同名活动不是正文标题；`Sign In` 在该图也见于尚未开放的后续格，不能当成可领。公开资料没有证明所有语种、领取后状态或跨日规则；仓库不收录游戏图。

1. **手动**打开活动页，在 OK-SP 的一次性任务运行「活动签到检查（只读）」。程序只截图和识字，不在真实客户端点击、导航或领取。
2. 英文开幕签到只在公测截图所示七列框架、固定标题、16:9 画幅和日格 OCR 都对上时，才用同列唯一 `Claim` 显示第几格可领。不是对日历“今天”的推断。缺字、有遮挡线索、有多个 `Claim`、错列或仅显示 `Sign In` 均保持未知。
3. 简体中文与十四日推演预留本地获准模板路径：活动正文标题和至少两个日格同屏，且 `sp_sign_today` 与 `sp_reward_ready` / `sp_reward_done` 同属唯一日格。未核实公开简中画面与已领状态，模板缺失或冲突不猜。专用任务向 OK 发出两次独立采集请求，结果一致且不能是同一个截图对象，才显示肯定状态。对象不同不证明捕获时戳一定不同，非到账核对。

云端验证命令：`python -m unittest discover`。独立合成窗口：`python -m tools.signin_synthetic_window`；离屏点击自测：安装 PySide6（Qt Essentials 足够）后运行 `QT_QPA_PLATFORM=offscreen python -m tools.signin_synthetic_window --smoke`。该窗口只接收自身输入，没有游戏资源/连接。离屏烟测加 `--with-ocr` 会把测试窗的实际图像交给临时 Tesseract，验证领取前、遮挡和关闭弹层后的观察状态；不等同生产 OCR、Windows 捕获或真实游戏验证。

可选固定图 OCR 自测：

`python -m unittest tests.test_signin_fixed_image`

依赖云端 Tesseract、DejaVu Sans、Pillow，缺失会跳过。临时合成图片分别覆盖明确 Claim 和仅 Sign In，经过真实 OCR 再进入状态解析；不使用真实游戏素材或生产 OnnxOCR。
