"""骑术单次领奖。模拟前台守卫、输入和录像顺序，不连接游戏。"""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.riding_reward import Reward, claim_once, read_reward


class RidingRewardTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root/'pending.json', root/'estate.txt')
        self.lease = SimpleNamespace(assert_valid=Mock())
        self.task = SimpleNamespace(config={'领取次数': 1, '仅测试首圈': False}, sleep=Mock())
        self.ready = Reward('ready', 235, (1212, 988), 25000)
        self.balance = Reward('balance', 210)
        self.paid = Reward('paid', amount=25000)
        self.native = Mock()
        self.guard = Mock()

    def attempt(self, normal=(), quick=(), budget=25):
        normal, quick = iter(normal), iter(quick)

        def read(*, debit_only=False):
            return next(quick if debit_only else normal, None)

        return claim_once(self.task, self.native, self.lease, self.journal, read, self.guard, budget)

    def test_disabled_no_budget_and_lap_only(self):
        with patch.dict(self.task.config, {'自动领取骑术奖励': True, '仅测试首圈': False,
                                          '本轮空闲行程上限': 25}, clear=True):
            self.assertEqual(self.attempt(), 0)
        for budget in (0, 24, 26, 25., True, 50):
            self.assertEqual(self.attempt(budget=budget), 0)
        for name, bad in [('领取次数', 0), ('领取次数', True), ('领取次数', 11), ('仅测试首圈', True)]:
            old = self.task.config[name]
            self.task.config[name] = bad
            self.assertEqual(self.attempt(), 0)
            self.task.config[name] = old
        self.guard.assert_not_called()
        self.native.click_client.assert_not_called()

    def test_ten_allowed_one_per_result(self):
        self.task.config['领取次数'] = 10
        frames = [self.ready]*3 + [self.paid]*2
        for invalid in (249, 251, 275, 250.0):
            self.assertEqual(self.attempt(frames, [self.balance], budget=invalid), 0)
        self.assertEqual(self.attempt(frames, [self.balance], budget=250), 25)
        self.assertEqual(self.attempt([self.paid], budget=225), 0)
        self.native.click_client.assert_called_once()

    def test_same_button_position_changes_from_claim_to_retry(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest('需要本地 OK 识别环境')
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[973:1006, 1098:1142] = 215
        anchors = {'ride_success', 'ride_best', 'ride_items', 'ride_cost', 'ride_skip', 'ride_reward_claim'}
        engine = Mock()
        engine.ocr.return_value = [[('235/300', .96)]]
        self.task.executor = SimpleNamespace(ocr_lib=lambda _: engine)

        def hit(name, *_args, **_kwargs):
            return (1212, 988) if name in anchors else None

        with patch('src.daily_flow.ocr.read_region_words') as text:
            text.side_effect = [('消耗:', '25'), ('领取奖励',), ('25000',)]
            self.assertEqual(read_reward(frame, self.task, hit), self.ready)
            text.side_effect = [('消耗:35',)]
            self.assertIsNone(read_reward(frame, self.task, hit))
            engine.ocr.return_value = [[('210/300', .99)]]
            self.assertEqual(read_reward(frame, self.task, hit, debit_only=True), self.balance)
            anchors.add('ride_again')
            self.assertIsNone(read_reward(frame, self.task, hit))
            anchors.difference_update(('ride_reward_claim', 'ride_cost', 'ride_skip'))
            anchors.update(('ride_exit', 'ride_reward_coin'))
            text.side_effect = [('30000',), ('25000',)]
            self.assertIsNone(read_reward(frame, self.task, hit))
            self.assertEqual(read_reward(frame, self.task, hit), self.paid)

    def test_moving_button_low_balance_or_changed_before_click(self):
        for changed in (None, self.paid, replace(self.ready, energy=24),
                        replace(self.ready, amount=0), replace(self.ready, point=(710, 990))):
            self.assertEqual(self.attempt([changed]*3), 0)
            self.assertEqual(self.attempt([self.ready, self.ready, changed]), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_quick_balance_then_two_reward_frames(self):
        def click(name, point, guard):
            self.assertTrue(self.journal.has_pending())
            self.assertEqual((name, point), ('riding_claim', self.ready.point))
            guard()
        self.native.click_client.side_effect = click
        result = self.attempt([self.ready]*3 + [self.paid, None, self.paid, self.paid],
                              [Reward('balance', 235), None, self.balance])
        self.assertEqual(result, 25)
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())

    def test_missing_debit_is_not_proved_by_reward(self):
        with self.assertRaisesRegex(RuntimeError, '结果不明'):
            self.attempt([self.ready]*3 + [self.paid]*2)
        self.assertTrue(self.journal.has_pending())
        with self.assertRaises(RuntimeError):
            self.attempt([self.ready]*3)
        self.native.click_client.assert_called_once()

    def test_wrong_debit_stops_even_when_later_frame_matches(self):
        with self.assertRaisesRegex(RuntimeError, '结果不明'):
            self.attempt([self.ready]*3 + [self.paid]*2, [Reward('balance', 211), self.balance])
        self.assertTrue(self.journal.has_pending())

    def test_wrong_reward_never_retries(self):
        with self.assertRaisesRegex(RuntimeError, '结果不明'):
            self.attempt([self.ready]*3 + [replace(self.paid, amount=30000)]*2, [self.balance])
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    def test_guard_fails_after_reservation(self):
        def cancel(name, point, guard):
            self.task.config['领取次数'] = 0
            guard()
        self.native.click_client.side_effect = cancel
        with self.assertRaisesRegex(RuntimeError, '结果不明'):
            self.attempt([self.ready]*3)
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    # Codex P1：本轮按 07 通过开始前检查后，赛道改为回执未核验的赛道，不得领奖扣行程。

    def test_codex_scenario_track_changed_after_preflight(self):
        from src.daily_flow.modules import riding_tracks
        self.task.config[riding_tracks.OPTION] = '白日大道教堂北区'
        track, reason = riding_tracks.readiness(self.task.config, lambda key: True)
        self.assertIsNone(reason)
        riding_tracks.freeze(self.task, track)
        self.task.config[riding_tracks.OPTION] = '四冠街公司分部'
        with self.assertRaisesRegex(RuntimeError, '赛道设置已变更'):
            self.attempt([self.ready]*3 + [self.paid]*2, [self.balance])
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_claim_boundary_refuses_unverified_receipt(self):
        from src.daily_flow.modules import riding_tracks
        for name in ('四冠街金融区', '四冠街公司分部', '莫戈街桥前区', '不存在'):
            self.task.config[riding_tracks.OPTION] = name
            self.assertEqual(self.attempt([self.ready]*3 + [self.paid]*2, [self.balance]), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())
        # 负对照：07 仍可领取。
        self.task.config[riding_tracks.OPTION] = '白日大道教堂北区'
        self.assertEqual(self.attempt([self.ready]*3 + [self.paid]*2, [self.balance]), 25)

    def test_track_changed_while_waiting_before_click(self):
        from src.daily_flow.modules import riding_tracks
        riding_tracks.freeze(self.task, riding_tracks.DEFAULT)

        def change(_seconds):
            self.task.config[riding_tracks.OPTION] = '四冠街公司分部'
        self.task.sleep.side_effect = change
        with self.assertRaisesRegex(RuntimeError, '赛道设置已变更'):
            self.attempt([self.ready]*3 + [self.paid]*2, [self.balance])
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())
