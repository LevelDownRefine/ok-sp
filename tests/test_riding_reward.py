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
        # 与正常运行相同：开始前冻结 07，本场赛前第 3 页核实过 07。
        from src.daily_flow.modules import riding_tracks
        riding_tracks.freeze(self.task, riding_tracks.DEFAULT)
        riding_tracks.prove(self.task, riding_tracks.DEFAULT)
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
        for name in ('四冠街金融区', '四冠街公司分部', '莫戈街桥前区'):
            # 即使本场赛前页核实过该赛道，回执未核验仍不领取。
            self.task.config[riding_tracks.OPTION] = name
            track = riding_tracks.TRACKS[riding_tracks.OPTIONS[name]]
            riding_tracks.freeze(self.task, track)
            riding_tracks.prove(self.task, track)
            self.assertEqual(self.attempt([self.ready]*3 + [self.paid]*2, [self.balance]), 0)
        self.task.config[riding_tracks.OPTION] = '不存在'
        riding_tracks.freeze(self.task, None)
        self.assertEqual(self.attempt([self.ready]*3 + [self.paid]*2, [self.balance]), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())
        # 负对照：07 仍可领取。
        self.task.config[riding_tracks.OPTION] = '白日大道教堂北区'
        riding_tracks.freeze(self.task, riding_tracks.DEFAULT)
        riding_tracks.prove(self.task, riding_tracks.DEFAULT)
        self.assertEqual(self.attempt([self.ready]*3 + [self.paid]*2, [self.balance]), 25)

    def test_track_changed_while_waiting_before_click(self):
        from src.daily_flow.modules import riding_tracks
        riding_tracks.freeze(self.task, riding_tracks.DEFAULT)
        riding_tracks.prove(self.task, riding_tracks.DEFAULT)

        def change(_seconds):
            self.task.config[riding_tracks.OPTION] = '四冠街公司分部'
        self.task.sleep.side_effect = change
        with self.assertRaisesRegex(RuntimeError, '赛道设置已变更'):
            self.attempt([self.ready]*3 + [self.paid]*2, [self.balance])
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())


try:
    import numpy as _np
except ImportError:  # 纯 Python 环境
    _np = None


class RidingRaceEvidenceTest(TestCase):
    """维护者复现（#81）：付费资格须绑定本场在赛前页实际核实过的赛道。

    配置始终为 07、领取次数 1；用替身帧驱动真实 Player，再接真实 claim_once。
    比赛画面不显示赛道名，中途接管时没有赛道证据。
    """
    HUD = ('laps', 'time', 'hoof', 'shift', 'ms')
    PAGE3 = ('title', 'chosen', 'final', 'ready')        # 07 赛前 3/3：自身出赛名
    PAGE3_08 = ('title', 'chosen_08', 'final', 'ready')
    FINISH = ('finish',)
    RESULT = ('success', 'best', 'cost', 'skip')          # 首通结算：跳过 / 领取奖励

    def setUp(self):
        if _np is None:
            self.skipTest('需要 OK 便携包视觉库')
        from src.daily_flow.modules import riding_tracks
        from src.daily_flow.modules.riding import Player
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root/'pending.json', root/'estate.txt')
        self.notes = []
        self.task = SimpleNamespace(config={'领取次数': 1, '仅测试首圈': False,
                                            riding_tracks.OPTION: '白日大道教堂北区'},
                                    sleep=Mock(), info_set=lambda k, v: self.notes.append((k, v)))
        track, reason = riding_tracks.readiness(self.task.config, lambda key: True)
        self.assertIsNone(reason)
        riding_tracks.freeze(self.task, track)  # 与 RidingTask.run 相同
        self.player = Player()
        self.native = Mock()
        self.frame = _np.zeros((1080, 1920, 3), _np.uint8)
        self.frame[927:976, 1575:1647] = 220
        self.frame[1034:1041, 787:1134] = (165, 220, 144)  # 绿条满

    def feed(self, *pages):
        from src.daily_flow.modules import riding
        views = []
        for seen in pages:
            def hit(name, x, y, r, b, threshold=.90, seen=seen):
                return ((x+r)//2, (y+b)//2) if name[5:] in seen else None
            # 赛中画面：可识别的比赛标志、速度和路标（不显示赛道名）。
            with patch.object(riding, '_course', return_value=((30, 1), (0, 0), (-1, -1))):
                views.append(self.player.step(self.frame, self.task, hit))
        return views

    def claim(self, count=1):
        ready = Reward('ready', 235, (1212, 988), 25000)
        normal = iter([ready]*3 + [Reward('paid', amount=25000)]*2)
        quick = iter([Reward('balance', 210)])

        def read(*, debit_only=False):
            return next(quick if debit_only else normal, None)
        return claim_once(self.task, self.native, SimpleNamespace(assert_valid=Mock()), self.journal,
                          read, Mock(), count*25)

    def test_mid_race_takeover_without_prerace_evidence_never_pays(self):
        # 跳过赛前核对，直接从（08 的）赛中画面开始：照常免费接管比赛。
        views = self.feed(*[self.HUD]*5, self.FINISH, self.RESULT)
        self.assertTrue(all('keys' in v for v in views[:5]))
        self.assertEqual(views[-1]['page'], 'result')
        self.assertEqual(self.claim(), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())
        self.assertTrue(any('赛前页核实' in str(v) for _, v in self.notes), self.notes)

    def test_verified_07_claims_normally(self):
        views = self.feed(self.PAGE3, *[self.HUD]*5, self.FINISH, self.RESULT)
        self.assertEqual(views[0]['label'], '使用当前骑手和坐骑')
        self.assertEqual(self.claim(), 25)
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())

    def test_free_path_with_zero_claims(self):
        self.task.config['领取次数'] = 0
        from src.daily_flow.modules import riding_tracks
        riding_tracks.freeze(self.task, riding_tracks.DEFAULT)
        views = self.feed(*[self.HUD]*5, self.FINISH, self.RESULT)
        self.assertTrue(all('keys' in v for v in views[:5]))
        self.assertEqual(views[-1]['page'], 'result')
        self.assertEqual(self.claim(count=0), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_new_race_after_settlement_needs_fresh_evidence(self):
        # 核实过 07 并完赛；随后未经赛前页又开始一场（来源不明），本场不得付费。
        self.feed(self.PAGE3, *[self.HUD]*3, self.FINISH, self.RESULT, *[self.HUD]*3, self.FINISH, self.RESULT)
        self.assertEqual(self.claim(), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_other_track_evidence_clears_eligibility(self):
        # 核实 07 后又出现其他赛道的赛前页：本轮停止，付费资格同时作废。
        views = self.feed(self.PAGE3, self.PAGE3_08)
        self.assertEqual(views[-1]['page'], 'stuck')
        self.feed(*[self.HUD]*3, self.FINISH, self.RESULT)
        self.assertEqual(self.claim(), 0)
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())


class RidingRetryLoopTest(TestCase):
    """维护者复审（#81）：用真实 _play 与重建的 Player 复现「重新挑战」直接进入比赛。

    07 赛前第 3 页核实、领取次数 2：第 1 笔可领；第 2 场不经赛前页只免费完赛，
    不提交、不建待核记录；重新经过赛前页的对照才恢复领取。读奖励用替身，其余为真实循环。
    """
    PAGE3 = {'title', 'chosen', 'final', 'ready'}
    HUD = {'laps', 'time', 'hoof', 'shift'}
    CLAIM = {'success', 'best', 'cost', 'skip'}            # 首通结算：跳过 / 领取奖励
    PAID = {'success', 'best', 'items', 'exit', 'again'}   # 到账后：退出 / 重新挑战

    def setUp(self):
        if _np is None:
            self.skipTest('需要 OK 便携包视觉库')
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root/'pending.json', root/'estate.txt')

    def run_loop(self, second_round_prerace):
        from src.daily_flow.actions import acquire_window_lease
        from src.daily_flow.activities import run_activity
        from src.daily_flow.modules import riding, riding_reward, riding_tracks
        frames, tags = [], {}

        def add(kind, n, energy=None):
            for _ in range(n):
                frame = _np.zeros((1080, 1920, 3), _np.uint8)
                frame[927:976, 1575:1647] = 220
                key = len(tags) + 1
                frame[0, 0, 0], frame[0, 1, 0] = key % 256, key // 256
                tags[key] = kind, energy
                frames.append(frame)

        def round_(energy, prerace):
            if prerace:
                add('page3', 4)
            add('race', 6)
            add('finish', 3)
            add('claim', 6, energy)
            add('paid', 8, energy)

        round_(235, True)
        second = len(frames)  # 「重新挑战」派发后画面直接切到第 2 场（不残留结算帧）
        round_(210, second_round_prerace)
        win = SimpleNamespace(hwnd=7)
        native = SimpleNamespace(hwnd_window=win, target=7, size=(1920, 1080), check=Mock(),
                                 click_client=Mock(), is_child_session=True, manual_keys_pressed=lambda: [],
                                 _key_controller=lambda key: (Mock(), key))
        executor = SimpleNamespace(method=SimpleNamespace(hwnd_window=win), feature_set=Mock(),
                                   _last_frame_time=0, check_enabled=Mock())
        self.notes = []
        # 结算按钮的文字复核：替身只认「重新挑战」。
        ocr = Mock(return_value=[SimpleNamespace(name='重新挑战')])
        task = SimpleNamespace(executor=executor, sleep=Mock(), ocr=ocr,
                               info_set=lambda k, v: self.notes.append((k, v)),
                               config={'总超时（秒）': 60, '末关额外次数': 0, '当前关为末关': True,
                                       '通关后进入下一关': False, '领取次数': 2, '仅测试首圈': False,
                                       riding_tracks.OPTION: '白日大道教堂北区'})

        cursor = {'i': 0}

        def click(name, point, guard):
            guard()
            if name == 'activity_result':
                cursor['i'] = second

        native.click_client.side_effect = click

        def next_frame():
            i = min(cursor['i'], len(frames) - 1)
            cursor['i'] += 1
            executor._last_frame_time += 1
            return frames[i].copy()
        task.next_frame = next_frame

        def tag(frame):
            return tags[int(frame[0, 0, 0]) + 256 * int(frame[0, 1, 0])]

        def match(frame, _features, spec, _threshold):
            kind, _ = tag(frame)
            seen = {'page3': self.PAGE3, 'race': self.HUD, 'finish': {'finish'},
                    'claim': self.CLAIM, 'paid': self.PAID}[kind]
            key = spec.name.removeprefix('sp_auto_ride_')
            if key not in seen:
                return None
            x, y, r, b = spec.region
            return round((x+r)*960), round((y+b)*540)

        def read(frame, _task, _hit, *, debit_only=False):
            kind, energy = tag(frame)
            if kind == 'claim':
                return Reward('balance', energy) if debit_only else Reward('ready', energy, (1212, 988), 25000)
            if kind == 'paid':
                return Reward('balance', energy - 25) if debit_only else Reward('paid', amount=25000)
            return None

        track, reason = riding_tracks.readiness(task.config, lambda key: True)
        self.assertIsNone(reason)
        riding_tracks.freeze(task, track)  # 与 RidingTask.run 相同
        with (acquire_window_lease() as lease,
              patch('src.daily_flow.activities.unique_hit', side_effect=match),
              patch.object(riding_reward, 'read_reward', side_effect=read),
              patch.object(riding, '_course', return_value=((30, 1), (0, 0), (-1, -1)))):
            status = run_activity(task, native, lease, self.journal, 'riding', riding.Player, ())
        names = [call.args[0] for call in native.click_client.call_args_list]
        return status, names

    def test_retry_without_prerace_finishes_free_and_never_submits(self):
        status, names = self.run_loop(second_round_prerace=False)
        self.assertEqual(names.count('riding_claim'), 1, names)
        self.assertIn('重新挑战', ''.join(str(v) for _, v in self.notes))
        self.assertIn('activity_result', names)
        self.assertIn('1/2', status)
        self.assertFalse(self.journal.has_pending())
        self.assertTrue(any('赛前页核实' in str(v) for _, v in self.notes), self.notes)

    def test_retry_through_prerace_restores_claim(self):
        status, names = self.run_loop(second_round_prerace=True)
        self.assertEqual(names.count('riding_claim'), 2, (status, names))
        self.assertIn('2/2', status)
        self.assertFalse(self.journal.has_pending())
