"""#89 城中漫游领取后的到账核验：合成时钟、真实 FrameGate、ActionGateway 与 ActionJournal。

仅合成测试。画面序列按卡面记录重放：领取前足迹 0、可领 3 项、礼盒 0；领取后两次未识别，
随后连续可识别的漫游页。任务名与奖励数值均为虚构。"""
from itertools import chain, cycle
import json
import unittest

from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.modules.pc_ui import page
from src.daily_flow.modules.reward_ui import CLOSE, ESC, MENU, OVERLAY, PC, ROAM, Profile, Snapshot, Target
from src.daily_flow.modules import roam as roam_module
from src.daily_flow.modules.roam import RoamModule
from src.daily_flow.actions import WindowLeaseManager
from tests.test_detective import Driver, HOME_VIEW, OVERLAY_VIEW, Screens, StageHarness, U, np

A, B, C = ('任务甲', 20), ('任务乙', 10), ('任务丙', 8)
ROWS = (A, B, C)
CLAIM = Target('roam_claim', (1542, 364))
MENU_ROAM = page(MENU, (Target('roam_entry', (559, 481)),))
BEFORE = page(ROAM, (CLAIM,), (0, ROWS, (), ()))
GIFT20 = Target('footprint_claim', (328, 688))
TIERS = (100, 80, 60, 40, 20)


def roam(total, rows=(), gifts=None, done=(), targets=None):
    """按 read_roam 的约束生成读数：足迹以内的档位只能可领或已领。"""
    if gifts is None:
        gifts = tuple(t for t in TIERS if t <= total and t not in done)
    if targets is None:
        targets = (CLAIM,) if rows else (GIFT20,) if gifts == (20,) else ()
    return page(ROAM, targets, (total, rows, gifts, done))


ALL_CLAIMED = roam(38, gifts=(20,))      # 三行一次消失，合计 +38，20 档亮起
GIFT_TAKEN = roam(38, gifts=(), done=(20,))
ARRIVED = 'arrived'
OBSERVED_READ_COST = .72                 # 让 44 次读取约占记录中的 38 秒


def receipt_evidence(before, after):
    # 按属性取用，基线源码缺少分类时以断言失败呈现，而非导入错误。
    classify = getattr(roam_module, 'receipt_evidence', None)
    return classify(before, after) if classify else (None, '')


class SlowScreens(Screens):
    """每次读取另加识别耗时；一段画面可以是「前缀 + 无限交替」。"""

    def advance(self):
        phase = next(self.phases, None)
        if isinstance(phase, tuple) and phase and isinstance(phase[-1], cycle):
            self.source = chain(phase[:-1], phase[-1])
        elif phase is not None:
            self.phases = chain((phase,), self.phases)
            super().advance()

    def __call__(self):
        self.clock.now += OBSERVED_READ_COST
        return super().__call__()


@unittest.skipUnless(np is not None, 'NumPy required for FrameGate frames')
class RoamReceiptTests(StageHarness):
    def run_roam(self, *after, follow=()):
        phase = after if isinstance(after[-1], cycle) else list(after)
        self.screens = SlowScreens(self.clock, ([MENU_ROAM], [BEFORE], phase, *follow))
        self.driver = Driver(self.screens, self.task)
        with WindowLeaseManager().acquire() as lease:
            return RoamModule(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, self.driver, self.screens)

    def assertKeptOnePending(self, result, *parts):
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertEqual(self.driver.sent, ['roam_entry', 'roam_claim'])   # 不重发、不按 Esc
        self.assertFalse(result.returned_home)
        self.assertEqual(result.verified_actions, 0)
        files = sorted(p.name for p in self.journal.path.parent.iterdir())
        self.assertEqual(files, ['action.json'])
        record = json.loads(self.journal.path.read_text(encoding='utf8'))
        self.assertEqual((record['module_id'], record['target_key'], record['uncertain']),
                         ('roam', 'roam_claim', ''))
        for part in (*parts, '领取结果不明，未重试'):
            self.assertIn(part, result.note)
        self.assertNotIn('未取得连续一致的页面证据', result.note)
        for name, _ in ROWS:
            self.assertNotIn(name, result.note)
        # 待核验记录仍在时，下一轮不发任何输入。
        again = self.run_roam(BEFORE)
        self.assertEqual(again.status, ModuleStatus.UNCERTAIN)
        self.assertEqual(self.driver.sent, [])

    def assertContinued(self, result):
        self.assertEqual(self.driver.sent, ['roam_entry', 'roam_claim', 'footprint_claim', CLOSE, ESC])
        self.assertEqual(result.verified_actions, 2)
        self.assertEqual(result.status, ModuleStatus.PARTIAL)          # 足迹未到 100
        self.assertIn('初始 0，足迹 38', result.note)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def follow_gift(self):
        return ([OVERLAY_VIEW], [GIFT_TAKEN], [HOME_VIEW])

    # 卡面序列：两次未识别后 42 次漫游页，目标行仍在。
    def test_observed_sequence_target_row_still_present_keeps_one_pending(self):
        started = self.clock()
        result = self.run_roam(U, U, roam(38, ROWS))
        reads = self.screens.reads
        self.assertKeptOnePending(
            result, '漫游领取后复核 44 帧未确认到账（未识别页面 2 帧，目标行仍在 42 帧）',
            '核验条件不符，最后一帧漫游页为目标行仍在（足迹差额 +38，消失 0 行合计 +0）')
        self.assertGreater(reads, 44)
        self.assertGreater(self.clock() - started, 38)

    def test_total_deadline_during_wait_keeps_its_own_reason(self):
        self.gateway.deadline = self.clock() + 15
        result = self.run_roam(U, U, roam(38, ROWS))
        self.assertEqual(self.driver.sent, ['roam_entry', 'roam_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(result.note.startswith('总超时'))
        self.assertNotIn('漫游领取后复核', result.note)
        self.assertTrue(self.journal.has_pending())

    def test_unchanged_page_is_reported_as_unchanged(self):
        result = self.run_roam(U, U, BEFORE)
        self.assertKeptOnePending(result, '未识别页面 2 帧，漫游页与领取前相同 42 帧',
                                  '最后一帧漫游页为漫游页与领取前相同（足迹差额 +0）')

    # 一次消失多项：合计一致则继续，后续礼盒单独核验。
    def test_several_rows_vanish_at_once_with_matching_total_continues(self):
        result = self.run_roam(U, U, ALL_CLAIMED, follow=self.follow_gift())
        self.assertContinued(result)

    def test_several_rows_vanish_with_excess_total_stops(self):
        result = self.run_roam(U, U, roam(48, gifts=(40, 20), targets=()))
        self.assertKeptOnePending(result, '足迹增加超过已消失行合计 42 帧',
                                  '（足迹差额 +48，消失 3 行合计 +38）')

    # 足迹计数动画：中途读数不算，追平后两帧一致才继续；停在半途则说明原因。
    def test_footprint_animation_waits_until_total_matches(self):
        result = self.run_roam(U, roam(12, targets=()), U, roam(25, targets=()), roam(25, targets=()),
                               ALL_CLAIMED, follow=self.follow_gift())
        self.assertContinued(result)

    def test_footprint_stuck_midway_is_counting_not_arrival(self):
        result = self.run_roam(U, U, roam(25, targets=()))
        self.assertKeptOnePending(result, '足迹增加未达已消失行合计，可能仍在计数动画 42 帧',
                                  '（足迹差额 +25，消失 3 行合计 +38）')

    def test_single_row_claim_only_removes_target(self):
        one = roam(20, (B, C))
        self.assertEqual(receipt_evidence(BEFORE, one)[0], ARRIVED)
        self.assertEqual(receipt_evidence(BEFORE, roam(20, (A, C)))[0], 'target')
        self.assertEqual(receipt_evidence(BEFORE, roam(20, ((A[0], 30), B, C)))[0], 'row_value')
        self.assertEqual(receipt_evidence(BEFORE, roam(0, (B, C)))[0], 'not_increased')

    # 档位变化：新亮起的档位合法；未领就打勾或档位与足迹不符均不合法。
    def test_tier_changes(self):
        self.assertEqual(receipt_evidence(BEFORE, ALL_CLAIMED)[0], ARRIVED)
        for bad in (roam(38, gifts=(), done=(20,)), roam(38, gifts=(40, 20)), roam(38, gifts=())):
            with self.subTest(bad=bad.payload):
                self.assertEqual(receipt_evidence(BEFORE, bad)[0], 'tier')
                self.assertFalse(RoamModule.verified(BEFORE, bad))
        result = self.run_roam(U, U, roam(38, gifts=(), done=(20,)))
        self.assertKeptOnePending(result, '礼盒档位状态不合法 42 帧')

    # 两帧不一致：已符合条件但画面不稳定，与条件不符分开说明。
    def test_arrival_with_jittering_target_is_unstable_not_mismatch(self):
        moved = roam(20, (B, C), targets=(Target('roam_claim', (1542, 365)),))
        result = self.run_roam(U, U, cycle([roam(20, (B, C)), moved]))
        self.assertKeptOnePending(result, '符合到账条件 42 帧',
                                  '已符合到账条件但画面不稳定，相邻新帧目标位置不一致 41 次')
        self.assertNotIn('核验条件不符', result.note)

    def test_arrival_with_flickering_new_row_is_unstable_reading(self):
        extra = roam(20, (B, C, ('任务丁', 10)))
        result = self.run_roam(U, U, cycle([roam(20, (B, C)), extra]))
        self.assertKeptOnePending(result, '相邻新帧读数不一致 41 次')

    def test_isolated_arrival_frames_are_unstable(self):
        result = self.run_roam(U, U, cycle([ALL_CLAIMED, roam(25, targets=())]))
        self.assertKeptOnePending(result, '符合到账条件 21 帧', '足迹增加未达已消失行合计，可能仍在计数动画 21 帧',
                                  '已符合到账条件但未连续两帧出现，画面不稳定')

    def test_brief_arrival_then_two_equal_frames_still_confirms(self):
        result = self.run_roam(U, ALL_CLAIMED, roam(25, targets=()), ALL_CLAIMED, ALL_CLAIMED,
                               follow=self.follow_gift())
        self.assertContinued(result)

    # 礼盒领取后的复核也说明原因，弹层只按一次关闭。
    def test_gift_still_ready_after_overlay_keeps_pending(self):
        before = roam(38, gifts=(20,))
        self.screens = SlowScreens(self.clock, ([before], [OVERLAY_VIEW], [before]))
        self.driver = Driver(self.screens, self.task)
        with WindowLeaseManager().acquire() as lease:
            result = RoamModule(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, self.driver, self.screens)
        self.assertEqual(self.driver.sent, ['footprint_claim', CLOSE])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())
        self.assertIn('漫游领取后弹层已关闭（关闭前复核 2 帧：奖励弹层 2 帧）；'
                      '关闭后复核 44 帧未确认到账（漫游页与领取前相同 44 帧）：核验条件不符', result.note)

    def run_gift(self, *after):
        before = roam(38, gifts=(20,))
        self.screens = SlowScreens(self.clock, ([before], after if isinstance(after[-1], cycle) else list(after)))
        self.driver = Driver(self.screens, self.task)
        with WindowLeaseManager().acquire() as lease:
            return RoamModule(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, self.driver, self.screens)

    # 弹层闪烁、从未连续两帧一致：说明弹层阶段不稳定，不按关闭，不归为漫游页条件不符。
    def test_flickering_gift_overlay_is_reported_as_overlay_stage(self):
        result = self.run_gift(U, cycle([OVERLAY_VIEW, U]))
        self.assertEqual(self.driver.sent, ['footprint_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())
        self.assertIn('漫游领取后复核 44 帧未确认到账（未识别页面 22 帧，奖励弹层 22 帧）'
                      '：领取弹层未稳定，未连续两帧一致或缺少关闭按钮，未关闭', result.note)
        self.assertNotIn('未见可识别的漫游页', result.note)
        self.assertNotIn('弹层已关闭', result.note)

    # 行领取不接受弹层：同样的闪烁仍按条件不符说明。
    def test_overlay_during_row_claim_is_not_overlay_stage(self):
        result = self.run_roam(U, cycle([OVERLAY_VIEW, U]))
        self.assertKeptOnePending(result, '：核验条件不符，未见可识别的漫游页')
        self.assertNotIn('领取弹层未稳定', result.note)

    # 足迹必须增加：奖励合计为零或负数的行不能抵消足迹不变或减少（基线 verified 的 total < new_total）。
    def test_footprint_must_increase_even_if_removed_sum_is_not_positive(self):
        cases = (((30, (('a', -10),), (20,), ()), (20, (), (20,), ())),
                 ((30, (('a', 5), ('b', -15)), (20,), ()), (20, (), (20,), ())),
                 ((30, (('a', 0),), (20,), ()), (30, (), (20,), ())))
        for before, after in cases:
            with self.subTest(before=before):
                b, a = page(ROAM, (), before), page(ROAM, (), after)
                self.assertFalse(RoamModule.verified(b, a))
                self.assertEqual(receipt_evidence(b, a)[0], 'not_increased')

    # 详细原因按异常类型识别；类型与原文都固定，防止改文字后悄悄退回笼统说明。
    def test_unstable_evidence_type_and_text_are_pinned(self):
        from src.daily_flow.modules import reward_cycle
        unstable = getattr(reward_cycle, 'UnstableEvidence', None)
        self.assertIsNotNone(unstable)
        self.assertTrue(issubclass(unstable, reward_cycle.FlowError))
        result = self.run_roam(U)
        self.assertIn('漫游领取后复核 44 帧未确认到账（未识别页面 44 帧）', result.note)
        from src.daily_flow.modules.mail import MailModule
        self.screens = SlowScreens(self.clock, ([HOME_VIEW],))
        self.driver = Driver(self.screens, self.task)
        self.journal.path.unlink()
        with WindowLeaseManager().acquire() as lease:
            other = MailModule(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, self.driver, self.screens)
        # 未传入 watch 的模块（此处为邮件）仍是原文。
        self.assertTrue(other.note.startswith('未取得连续一致的页面证据，'))

    # 足迹已满的独立分支保留：足迹不变时只认列表变化。
    def test_full_footprint_branch_is_separate(self):
        from src.daily import Item, READY, TODO
        rows = (('任务甲', 30), ('任务乙', 30))
        items = tuple(Item(n, '1/1 · 足迹 +30', '领取', READY) for n, _ in rows)
        other = Item('未完成丙', '0/1 · 足迹 +20', '前往', TODO)
        before = page(ROAM, (CLAIM,), (100, rows, (), TIERS, items + (other,)))
        after = page(ROAM, (CLAIM,), (100, rows[1:], (), TIERS, items[1:] + (other,)))
        self.assertEqual(receipt_evidence(before, after)[0], ARRIVED)
        stale = page(ROAM, (), (100, (), (), TIERS, ()))
        self.assertEqual(receipt_evidence(before, stale)[0], 'full')
        self.assertEqual(receipt_evidence(before, before)[0], 'unchanged')

    def test_page_presence_or_growth_alone_is_not_arrival(self):
        for view, code in ((U, 'unknown'), (OVERLAY_VIEW, 'overlay'), (HOME_VIEW, 'other'),
                           (page(ROAM, (), (38,)), 'format'), (roam(38, ROWS), 'target')):
            with self.subTest(code=code):
                self.assertEqual(receipt_evidence(BEFORE, view)[0], code)
                self.assertFalse(RoamModule.verified(BEFORE, view))

    def test_watch_counts_only_codes_and_differences(self):
        watch_type = getattr(roam_module, 'ReceiptWatch', None)
        self.assertIsNotNone(watch_type)
        watch = watch_type(BEFORE)
        for view in (U, Snapshot(OVERLAY), roam(12, targets=()), ALL_CLAIMED, ALL_CLAIMED):
            watch.see(view)
        self.assertEqual(watch.counts, {'unknown': 1, 'overlay': 1, 'counting': 1, ARRIVED: 2})
        self.assertEqual(watch.unstable, 0)
        # 中间隔着未符合条件的帧，前后两帧不算相邻，不计为画面不一致。
        watch = watch_type(BEFORE)
        for view in (roam(20, (B, C)), U, roam(20, (B, C), targets=(Target('roam_claim', (1542, 365)),))):
            watch.see(view)
        self.assertEqual(watch.unstable, 0)
        self.assertIn('已符合到账条件但未连续两帧出现', watch.reason())


if __name__ == '__main__':
    unittest.main()
