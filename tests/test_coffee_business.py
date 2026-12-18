"""合成关卡、订单和按钮证据。不连接游戏，不发送输入。"""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

try:
    import cv2
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, '需要本地 OpenCV 和 NumPy')
class BusinessTest(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.modules import coffee, coffee_business, coffee_reward
        self.c, self.biz, self.reward = coffee, coffee_business, coffee_reward
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.task = NS(config={}, sleep=Mock(), info_set=Mock())
        self.p = coffee.Player()

    def step(self, *names):
        def hit(k, x, y, r, b, threshold=.9):
            if k[7:] in names:
                return (x+r)//2, (y+b)//2
        return self.p.step(self.frame, self.task, hit)

    def test_peak_checks_both_tabs_start_and_marker(self):
        self.task.config[self.c.MODE] = self.c.PEAK
        self.frame[101:142, 113:234] = 220
        with patch.object(self.biz, '_read', return_value=('峰值营业',)):
            self.assertEqual(self.step('daily', 'active')['page'], 'peak_tab')
            self.assertNotIn('click', self.step('daily', 'active', 'peak_title'))
        self.frame[101:142, 113:234] = 0
        self.frame[105:138, 368:468] = 220
        self.frame[921:957, 1490:1550] = 220
        peak = ('daily', 'daily_tab', 'peak_title', 'peak_tab')
        with patch.object(self.biz, '_read', side_effect=[('20',), ('2',), ('开始制作',)]):
            self.assertNotIn('click', self.step(*peak))
            start = self.step(*peak)
            self.assertEqual(start['click'], (1645, 940))
            self.p.sent(start)
            self.assertNotIn('click', self.step(*peak))

    def test_first_unfinished_stage_rechecks_row_title_and_selection(self):
        self.task.config[self.c.MODE] = self.c.NEW
        self.frame[101:142, 113:234] = 220
        self.frame[912:952, 1613:1725] = 220
        self.frame[204:406, 60:350] = 200
        self.frame[258:282, 85:107] = 180
        self.frame[260:280, 90:104] = 30
        self.frame[228:268, 50:58] = 240
        keys = ('daily', 'active', 'start')
        self.assertEqual(self.biz.levels(self.frame), ([1, 0], 0))
        title = self.biz.STAGES[1]
        with patch.object(self.biz, '_read', return_value=(title,)):
            self.assertEqual(self.step(*keys)['click'], (230, 355))
            self.frame[335:375, 50:58] = 240
            self.assertNotIn('click', self.step(*keys))
            self.frame[228:268, 50:58] = 0
            self.assertNotIn('click', self.step(*keys, 'stage'))
            self.assertEqual(self.step(*keys)['level'], 1)
            self.p.cleared = 1
            self.assertNotIn('click', self.step(*keys))

    def test_live_tile_matching_recognizes_ice_but_rejects_a_tie(self):
        self.frame[337:352, 1446:1471] = 220
        tile = np.random.default_rng(3).integers(0, 255, (106, 102, 3), dtype=np.uint8)
        self.frame[215:321, 1599:1701] = tile
        self.frame[235:315, 365:442] = cv2.resize(tile, (77, 80), interpolation=cv2.INTER_AREA)
        keys = ('extras', 'syrup', 'fruit', 'medium')
        self.assertEqual(self.step(*keys)['label'], '冰块')
        self.frame[215:321, 1454:1556] = tile
        self.assertNotIn('click', self.step(*keys))

    def test_five_cups_require_launch_submissions_heat_and_next_order(self):
        self.task.config[self.c.MODE] = self.c.FAST
        self.frame[337:352, 1446:1471] = 220
        beans = ('beans', 'cups', 'fruit')
        self.assertEqual(self.step(*beans)['page'], 'stuck')
        self.task.config[self.c.END] = True
        self.assertEqual(self.step(*beans)['page'], 'stuck')
        self.p.sent(dict(page='list', level=self.c.LAST))
        for n in range(5):
            for _ in range(3):
                self.assertEqual(self.step(*beans)['page'], 'beans')
                self.assertEqual(self.p.cups, n)
            self.p.sent(dict(page='beans', label='下一步'))
            self.p.sent(dict(page='extras', label='下一步'))
            self.assertNotIn('keys', self.step(*beans))
            self.step('heat', 'powder')
            self.assertEqual(self.p.cups, n)
        pause = self.step(*beans)
        self.assertEqual(pause['keys'], ('esc',))
        self.assertEqual(self.step(*beans), pause)
        self.p.sent(pause)
        with patch.object(self.biz, '_read', side_effect=[
                ('放弃',), ('退出经营',), ('结束经营', '消耗20'), ('重置',),
                ('结束经营',), ('取消',), ('确认',)]):
            self.assertNotIn('click', self.step())
            leave = self.step()
            self.assertEqual(leave['page'], 'leave')
            self.p.sent(leave)
            self.assertNotIn('click', self.step())
            self.assertNotIn('click', self.step())
            end = self.step()
            self.assertEqual(end['page'], 'end')
            self.p.sent(end)
            self.assertNotIn('click', self.step())

    def test_two_button_reward_still_requires_price_and_receipt(self):
        hits = {'coffee_complete': (960, 199), 'coffee_claim': (1206, 988)}
        answers = [('营业完成', '经营评分'), ('跳过并退出',), ('260/300',), ('消耗:', '20'),
                   ('领取奖励',), ('1/1', '耗费空闲行程'), ('20000',)]

        def read():
            return self.reward.read_reward(self.frame, self.task, lambda k, *a: hits.get(k))

        with patch.object(self.reward, '_read', side_effect=answers):
            before = read()
        self.assertTrue(before.two_buttons)
        self.assertFalse(self.reward.verified(before, None))
        answers[3] = ('消耗:', '2')
        with patch.object(self.reward, '_read', side_effect=answers):
            self.assertIsNone(read())
        self.frame[925:952, 1240:1270, 2] = 220
        with patch.object(self.reward, '_read', side_effect=answers[:3]):
            self.assertIsNone(read())

    def run_views(self, views, *, result_label='重新挑战', **config):
        from src.daily_flow.activities import run_activity
        win = NS(hwnd=1)
        native = NS(hwnd_window=win, target=1, size=(1920,1080), point=None,
                    check=Mock(), click_client=Mock(), send_reward_esc=Mock())
        ex = NS(method=NS(hwnd_window=win), feature_set=Mock(), _last_frame_time=0)

        def next_frame():
            ex._last_frame_time += 1
            return self.frame.copy()

        self.task.config.update({'总超时（秒）': 60, '末关额外次数': 1, '当前关为末关': True,
                                 '通关后进入下一关': False, '领取次数': 0, **config})
        self.task.executor, self.task.next_frame = ex, next_frame
        self.task.ocr = Mock(return_value=[NS(name=result_label)])
        with patch.object(self.c.Player, 'step', side_effect=views):
            status = run_activity(self.task, native, NS(assert_valid=Mock()), NS(assert_clear=Mock()),
                                  'coffee', self.c.Player, ())
        return status, native

    def test_unclaimed_again_requires_separate_authorization_and_a_limit(self):
        end = dict(page='result', won=True, layout='three', again=(960,990))
        views = [dict(page='beans'), end, end, dict(page='beans'), end]
        for settings in ({}, {self.c.REPLAY: 1}, {self.c.REPLAY: True, '末关额外次数': 0}):
            _, native = self.run_views(views, **settings)
            native.click_client.assert_not_called()
        _, native = self.run_views(views, **{self.c.REPLAY: True})
        native.click_client.assert_called_once()

    def test_paid_progress_exits_only_after_verified_claim_and_uses_remaining_budget(self):
        start = dict(page='list', click=(1669,932), label='开始制作', level=0)
        end = dict(page='result', layout='two', won=True)
        paid = dict(page='result', layout='paid', won=True, exit=(708,991), again=(1214,990))
        views = [start, start, dict(page='beans'), end, end, paid, paid,
                 dict(page='beans'), end, end]
        with patch.object(self.reward, 'claim_once', return_value=20) as claim:
            status, native = self.run_views(views, result_label='退出', **{
                self.c.MODE:self.c.NEW, '领取次数':2, '通关后进入下一关':True, '当前关为末关':False})
        self.assertIn('2/2', status)
        self.assertEqual([c.args[-1] for c in claim.call_args_list], [40, 20])
        self.assertEqual([c.args[1] for c in native.click_client.call_args_list], [(1669,932),(708,991)])

    def test_peak_summary_requires_explicit_continue_prompt(self):
        self.task.config[self.c.MODE] = self.c.PEAK
        self.p.entered = True
        with patch.object(self.c, '_read', side_effect=[
                ('营业完成', '经营评分'), ('补充',), ('营业完成', '经营评分'), ('点击空白处继续',)]):
            self.assertNotIn('click', self.step('complete', 'stars'))
            summary = self.step('complete', 'stars')
            self.assertEqual(summary['page'], 'summary')
            self.p.sent(summary)
            self.assertNotIn('click', self.step('complete', 'stars'))

    def test_executor_rejects_unrequested_early_end(self):
        action = dict(page='end', label='确认结束经营', click=(1131,640))
        for settings in ({}, {self.c.MODE: self.c.FAST, self.c.END: True}):
            status, native = self.run_views([action, action], **settings)
            self.assertIn('授权', status)
            native.click_client.assert_not_called()

    def test_revoke_before_pause(self):
        def revoke():
            self.task.config[self.c.END] = False
            yield dict(page='pause', label='暂停', keys=('esc',))
        with self.assertRaisesRegex(RuntimeError, '授权已变更'):
            self.run_views(revoke(), **{self.c.MODE:self.c.FAST, self.c.END:True})
