"""合成关卡、订单和按钮证据。不连接游戏，不发送输入。"""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, '需要本地 OpenCV 和 NumPy')
class BusinessTest(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.modules import coffee, coffee_reward
        self.c, self.reward = coffee, coffee_reward
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.task = NS(config={}, sleep=Mock(), info_set=Mock())
        self.p = coffee.Player()

    def step(self, *names):
        def hit(k, x, y, r, b, threshold=.9):
            if k[7:] in names:
                return (x+r)//2, (y+b)//2
        return self.p.step(self.frame, self.task, hit)

    def test_original_daily_start_and_peak_returns_to_daily(self):
        self.frame[101:142, 113:234] = 220
        self.frame[912:952, 1613:1725] = 220
        for mode in ('日常营业·未通关', '五杯速刷', '峰值营业'):
            self.task.config.update({'营业模式': mode, '允许五杯后提前结束经营': True})
            self.assertEqual(self.step('daily','active','stage','start')['label'],
                             '理论与实践 · 开始制作')
        self.assertNotIn('click', self.step('daily','active','peak_title','stage','start'))
        self.frame[101:142, 113:234] = 0
        self.frame[105:138, 368:468] = 220
        action = self.step('daily','daily_tab','peak_title','peak_tab','start')
        self.assertEqual(action['label'], '切换至日常营业')
        self.assertEqual(action['page'], 'stage')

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

    def test_unclaimed_replay_is_explicitly_limited_and_no_cost(self):
        end = dict(page='result', won=True, layout='three', again=(960,990))
        views = [dict(page='beans'), end, end, dict(page='beans'), end]
        for settings in ({'当前关为末关': False}, {'末关额外次数': 0}):
            _, native = self.run_views(views, **settings)
            native.click_client.assert_not_called()
        _, native = self.run_views(views)
        native.click_client.assert_called_once()

    def test_legacy_paid_budget_does_not_carry_over_from_another_mode(self):
        with patch.object(self.reward, 'claim_once') as claim:
            status, native = self.run_views([], **{'营业模式':'峰值营业','领取次数':2})
        self.assertIn('未迁移', status)
        claim.assert_not_called()
        native.click_client.assert_not_called()

    def test_retained_daily_reward_retries_only_after_receipt(self):
        end = dict(page='result', layout='two', won=True)
        paid = dict(page='result', layout='paid', won=True, again=(1214,990))
        views = [dict(page='beans'), end, end, paid, paid, dict(page='beans'), end, end]
        with patch.object(self.reward, 'claim_once', return_value=20) as claim:
            status, native = self.run_views(views, **{'领取次数':2})
        self.assertEqual([c.args[-1] for c in claim.call_args_list], [40,20])
        native.click_client.assert_called_once()
        self.assertEqual(native.click_client.call_args.args[1], (1214,990))
        self.assertIn('2/2', status)
