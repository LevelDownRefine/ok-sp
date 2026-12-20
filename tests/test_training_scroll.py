"""只用模拟窗口及鼠标控制器验证 OK 原生滚轮，不访问桌面。"""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from src import estate_live as live
except ImportError:
    live = None


@unittest.skipIf(live is None, '需要 Windows OK 运行库')
class TrainingScrollTests(unittest.TestCase):
    point = (1160, 672)

    def setUp(self):
        self.mouse = Mock()
        self.mouse.position = (10, 15)
        fake = SimpleNamespace(mouse=SimpleNamespace(Controller=lambda: self.mouse))
        self.enterContext(patch.dict(sys.modules, {'pynput': fake}))
        window = SimpleNamespace(hwnd=42, top_hwnd=42, top_offset_x=0, top_offset_y=0)
        native = self.native = live.LiveInput.__new__(live.LiveInput)
        native.target = 42
        native.identity = object()
        native.size = (1920, 1080)
        native.point = None
        native._training_scrolled = False
        native.hwnd_window = window
        native.capture = SimpleNamespace(hwnd_window=window, capture_hwnd=42,
                                         get_abs_cords=lambda x,y:(x+250,y+125))
        self.enterContext(patch.object(live.Window, 'identify', return_value=native.identity))
        self.enterContext(patch.object(live, 'time', SimpleNamespace(sleep=lambda _:None)))
        self.enterContext(patch.object(live.win32api, 'GetAsyncKeyState', return_value=0))
        self.enterContext(patch.object(live.win32gui, 'ClientToScreen',
                                       side_effect=lambda _, p:(p[0]+250,p[1]+125)))
        self.enterContext(patch.object(live.win32gui, 'GetCursorPos', side_effect=lambda:self.mouse.position))
        self.focus = self.enterContext(patch.object(live.win32gui, 'GetForegroundWindow', return_value=42))
        self.owner = self.enterContext(patch.object(live.win32gui, 'WindowFromPoint', return_value=42))
        self.guard = Mock()

    def test_native_scroll_is_single_down_not_click(self):
        self.native.training_scroll(self.point, self.guard)
        self.assertEqual(self.mouse.position, (1410, 797))
        self.mouse.scroll.assert_called_once_with(0, -1)
        self.mouse.press.assert_not_called()
        self.mouse.click.assert_not_called()
        self.assertIsNone(self.native.point)
        self.assertEqual(self.guard.call_count, 2)
        with self.assertRaisesRegex(RuntimeError, '不重复'):
            self.native.training_scroll(self.point, self.guard)
        self.mouse.scroll.assert_called_once()

    def test_hotel_scroll_checks_every_tick_and_aborts_on_page_change(self):
        self.assertEqual(self.native.hotel_scroll(self.guard, 3, Mock(side_effect=[True, True, False])), 2)
        self.assertEqual(self.mouse.position, (440, 865))
        self.assertEqual(self.mouse.scroll.call_count, 2)
        self.assertIsNone(self.native.point)
        self.assertFalse(self.native._training_scrolled)
        self.mouse.scroll.side_effect = lambda *_: setattr(self.focus, 'return_value', 99)
        with self.assertRaisesRegex(RuntimeError, '不在前台'):
            self.native.hotel_scroll(self.guard, 3, lambda: True)
        self.assertEqual(self.mouse.scroll.call_count, 3)
        self.assertIsNone(self.native.point)
        with self.assertRaises(RuntimeError):
            self.native.hotel_scroll(self.guard, 4, lambda: True)

    def test_hand_hover_guard_only_sees_current_click_position(self):
        seen = []
        self.native.point = (581,965)
        with patch.object(self.native, 'click') as click:
            self.native.click_client('activity_hand', (691,965), lambda: seen.append(self.native.point))
            self.assertEqual(seen, [None,(691,965)])
            click.assert_called_once()

    def test_hotel_side_pulse_releases_while_forward_continues_and_on_failure(self):
        keyboard = Mock()
        self.native._key_controller = lambda key: (keyboard, key)
        ticks = iter(range(100))
        live.time.monotonic = lambda: next(ticks) * .02
        def check():
            if keyboard.release.called:
                keyboard.release.assert_called_once_with('d')
                return True
            return False
        self.native.activity_keys(('w','d'), .5, self.guard, release_when=check)
        expected = [('press', 'w'), ('press', 'd'), ('release', 'd'), ('release', 'w')]
        self.assertEqual([(k,args[0]) for k,args,_ in keyboard.method_calls],expected)
        keyboard.reset_mock()
        with self.assertRaises(RuntimeError):
            self.native.activity_keys(('w','d'), .5, self.guard, release_when=Mock(side_effect=RuntimeError))
        self.assertEqual([(k,args[0]) for k,args,_ in keyboard.method_calls],expected)

    def test_tracked_walk_releases_on_interruption_and_rejects_unguarded_long_press(self):
        from src.daily_flow.modules.hotel import _walk
        import numpy as np
        keyboard = Mock()
        self.native._key_controller = lambda key: (keyboard, key)
        with self.assertRaises(RuntimeError):
            self.native.activity_keys(('w',), 2.1, self.guard)
        with self.assertRaises(RuntimeError):
            self.native.activity_keys(('w',), 6.1, self.guard, release_when=lambda:False)
        keyboard.press.assert_not_called()
        frame = np.zeros((1080,1920,3),np.uint8)
        track = Mock()
        action = ('靠近战斗门','w')
        track.follow.return_value = action
        for second in (None, frame, RuntimeError('lost focus'), frame[:720]):
            with self.subTest(second=type(second)):
                keyboard.reset_mock()
                self.native.capture.get_frame_for_probe = Mock(side_effect=[frame, second])
                if second is None:
                    self.assertEqual(_walk(self.native, self.guard, track, action, 6.),'取帧超时')
                else:
                    with self.assertRaises(RuntimeError):
                        _walk(self.native, self.guard, track, action, 2.1)
                keyboard.press.assert_called_once_with('w')
                keyboard.release.assert_called_once_with('w')

    def test_training_turn_is_relative_bounded_and_foreground_only(self):
        self.mouse.position = (1210,665)
        with patch.object(live.win32gui,'ScreenToClient',return_value=(960,540)), \
             patch.object(live.win32api,'mouse_event') as send:
            self.native.training_turn('right', self.guard)
            self.native.training_turn('left_small', self.guard)
            self.assertEqual([call.args for call in send.call_args_list],
                             [(1,500,0,0,0),(1,-500,0,0,0)])
            self.focus.return_value = 93
            with self.assertRaises(RuntimeError):
                self.native.training_turn('right', self.guard)
            self.assertEqual(send.call_count,2)

    def test_hotel_turn_is_separate_from_training_and_centers_before_walk(self):
        from src.daily_flow.modules.hotel_door import _direction

        self.mouse.position = (1210, 665)
        with patch.object(live.win32gui, 'ScreenToClient', return_value=(960, 540)), \
             patch.object(live.win32api, 'mouse_event') as send:
            for outcome in ('left_small', 'right_small', 'left', 'right'):
                self.assertEqual(self.native.hotel_turn(outcome, self.guard), 'turned')
            self.native.training_turn('right_small', self.guard)
            self.assertEqual([call.args[1] for call in send.call_args_list], [-50, 50, -200, 200, 500])
            self.assertEqual(send.call_count, 5)
            self.assertEqual(_direction(853, '战斗门')[1], 'left_small')
            self.assertEqual(_direction(878, '战斗门')[1], 'w')
            self.focus.return_value = 93
            with self.assertRaises(RuntimeError):
                self.native.hotel_turn('right_small', self.guard)
            self.assertEqual(send.call_count, 5)

    def test_hotel_turn_step_chunks_large_turn_and_recenters_near_edge(self):
        self.mouse.position = (1210, 665)  # client (960, 540)
        with patch.object(live.win32gui, 'ScreenToClient',
                          side_effect=lambda _, p: (p[0]-250, p[1]-125)), \
             patch.object(live.win32api, 'mouse_event') as send:
            self.assertEqual(self.native.hotel_turn_step(160, self.guard), 'turned')
            self.assertEqual([call.args[1] for call in send.call_args_list], [60, 60, 40])

            send.reset_mock()
            self.mouse.position = (2130, 665)  # client (1880, 540), 1880+60 >= 1920
            self.assertEqual(self.native.hotel_turn_step(60, self.guard), 'turned')
            self.assertEqual(self.mouse.position, (730, 665))  # recentered to client (480, 540)
            self.assertEqual([call.args[1] for call in send.call_args_list], [60])

            send.reset_mock()
            self.assertEqual(self.native.hotel_steer(-40, self.guard), 'turned')
            self.assertEqual([call.args[1] for call in send.call_args_list], [-40])
            for bad in (0, 61, -61, True, 20.5):
                with self.assertRaises(RuntimeError):
                    self.native.hotel_steer(bad, self.guard)

            for bad in (0, 1601, -1601, True, 50.5):
                with self.assertRaises(RuntimeError):
                    self.native.hotel_turn_step(bad, self.guard)

            self.focus.return_value = 93
            with self.assertRaises(RuntimeError):
                self.native.hotel_turn_step(60, self.guard)
            self.assertEqual(send.call_count, 1)

    def test_walk_steers_gently_while_holding_w_without_releasing(self):
        import numpy as np
        from src.daily_flow.modules.hotel import _walk

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        action = ('靠近战斗门', 'w')
        steered = []
        now = [0.0]

        class FakeTrack:
            portal = None
            reason = ''
            y = 280
            def __init__(self):
                self.xs = [965, 910, 1085]
                self.x = 965
            def follow(self, _f, walking=False):
                self.x = self.xs.pop(0)
                return action if self.xs else None

        track = FakeTrack()
        self.native.capture.get_frame_for_probe = Mock(
            side_effect=lambda _: np.zeros((1080, 1920, 3), dtype=np.uint8)
        )
        self.native.hotel_steer = lambda delta, guard: steered.append(delta) or 'turned'

        def fake_keys(keys, seconds, guard, release_when=None):
            for _ in range(3):
                now[0] += 0.1
                if release_when():
                    break

        with patch.object(self.native, 'activity_keys', side_effect=fake_keys), \
             patch('src.daily_flow.modules.hotel.monotonic', side_effect=lambda: now[0]):
            _walk(self.native, self.guard, track, action, 6.0)
        # 仅在偏移 +55px (>=35) 时微调，偏移 +15px (<35) 时不微调
        self.assertEqual(len(steered), 1)
        self.assertGreater(steered[0], 0)
        self.assertLessEqual(steered[0], 55)

    def test_rejects_card_action_area_other_sizes_and_wgc_mismatch(self):
        for point in ((1240, 672), (800, 812), (1160., 672), None):
            with self.assertRaises(RuntimeError):
                self.native.training_scroll(point, self.guard)
        self.native.size = (1280, 800)
        with self.assertRaises(RuntimeError):
            self.native.training_scroll(self.point, self.guard)
        self.native.size = (1920, 1080)
        self.native.capture.capture_hwnd = 10
        with self.assertRaisesRegex(RuntimeError, 'WGC'):
            self.native.training_scroll(self.point, self.guard)
        self.assertEqual(self.mouse.position, (10, 15))
        self.mouse.scroll.assert_not_called()

    def test_supported_resolution_maps_scroll_point(self):
        self.native.size = (1280, 720)
        self.native.training_scroll(self.point, self.guard)
        self.assertEqual(self.mouse.position, (1023, 573))
        self.mouse.scroll.assert_called_once_with(0, -1)

    def test_unguarded_move_or_covered_target_never_scrolls(self):
        self.owner.return_value = 17
        with self.assertRaisesRegex(RuntimeError, '遮挡'):
            self.native.training_scroll(self.point, self.guard)
        self.owner.return_value = 42
        with patch.object(self.native, 'move'):
            with self.assertRaisesRegex(RuntimeError, '偏移'):
                self.native.training_scroll(self.point, self.guard)
        self.assertIsNone(self.native.point)
        self.mouse.scroll.assert_not_called()

    def test_changed_coordinates_and_guard_cancellation(self):
        with patch.object(self.native.capture, 'get_abs_cords', return_value=(1420, 798)):
            with self.assertRaisesRegex(RuntimeError, '坐标'):
                self.native.training_scroll(self.point, self.guard)
        self.guard.side_effect = [None, RuntimeError('已取消')]
        with self.assertRaisesRegex(RuntimeError, '已取消'):
            self.native.training_scroll(self.point, self.guard)
        self.assertIsNone(self.native.point)
        self.mouse.scroll.assert_not_called()

    def test_focus_loss_after_move_and_backend_error_are_not_retried(self):
        self.focus.side_effect = [42, 42, 10]
        with self.assertRaisesRegex(RuntimeError, '不在前台'):
            self.native.training_scroll(self.point, self.guard)
        self.mouse.scroll.assert_not_called()
        self.focus.side_effect = None
        self.mouse.scroll.side_effect = OSError('模拟滚轮错误')
        with self.assertRaises(OSError):
            self.native.training_scroll(self.point, self.guard)
        with self.assertRaisesRegex(RuntimeError, '不重复'):
            self.native.training_scroll(self.point, self.guard)
        self.mouse.scroll.assert_called_once_with(0, -1)
        self.assertIsNone(self.native.point)
