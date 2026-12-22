# 交接

- 记录时间：2026-12-22
- 分支与核对过的提交：fix/vine-receipt-146，基于 origin/main 146baf7；修复 76743a1，测试 7c0064a 及后续补测
- 一行状态：内层确认的回执由外层只消费一次，确认后选牌暂缺按当前选牌处理；仅合成测试，无实机或回放
- 下一步具体动作：维护者审阅后开 PR；有脱敏实机帧时补回放；实机弃牌、出牌各数次，看停止时提示属于哪一类
- 阻塞或待维护者决定：
  1. #78 的「新手牌确认总期限」现在只约束确认前。新手牌在期限内已确认后，点选前指针移动越过 20 秒不再停止（原
     `test_click_guard_rechecks_deadline_after_pointer_move` 改为新语义）。点选前的新帧复核仍在
  2. `still_on_page` 中 `redeal_late` 对手牌页已不可达（点击前回执必已消费），保留作兜底
  3. 点选时发送前复核帧恰好未知仍直接停止（原有行为，提示为「红藤牌面或选中位置变化，未提交」），本卡未改
- 根因（origin/main）：
  - 内层 `vine.py:310-311` 两帧确认后调用 `confirm_hand` 并清空 `_submitted`，回执已消费
  - 外层 `activities.py` 的 `pending_hand` 只在下一次点击时清除（869 行）。确认后、点选前任何未知帧仍算等待上一手
    （418 行 awaiting_vine），沿用提交时刻的 18 秒（467 行），到期按 hand_timeout（473 行）报
    「出牌或弃牌后画面未恢复（过场）」（506 行）；带原因的暂缺不触发重新识别；按钮数字暂缺还会被当成
    「等待新手牌：剩余次数未确认」并放宽 counter_pass
- 已做改动：
  - `vine.py`：`Player.receipts`，`confirm_hand` 每手加一
  - `activities.py`：提交记 `receipt_base`；手牌页次数已扣且 receipts 增加时消费回执（清 pending_hand、复核计数与
    期限，`changed` 改为确认时刻）；`fresh_hand` 拦截未经本程序选牌出现的提交按钮；日志区分「上一手待确认」
    「新手牌已确认」「当前选牌（失败）」「新回合未就绪」
  - 测试：新增 `tests/test_vine_receipt.py`（真实 Player、FrameGate、按点击推进的牌桌替身）；
    test_activities、test_vine_long_animation 的 Player 替身按确认计回执；replay 日志文字；替身不再记录整帧
- 跑过的检查与结果：
  - 新测试 16 项；在 origin/main 源码上 7 项断言失败，另有 redeal、replay 各 1 项断言失败，无报错
  - 15 个定点变异杀死 14 个；`redeal_reviews` 确认时清零为等价变异（只在 pending_hand 期间读取，下次提交重置）
  - 全量（Docker 限内存 runner）：plain 1783 项、ok 1788 项，失败 0
- 待验证的假设：反馈中 18 秒停止前的暂缺画面属于「整桌收起」或「牌角暂不清」一类；停机图为占位图，未核实
- 等待的实机反馈：弃牌后约 2 秒确认新手牌、随后短暂暂缺时是否继续点选；停止时提示属于哪一类
