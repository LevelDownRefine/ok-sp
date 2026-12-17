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

    def test_training_turn_is_relative_bounded_and_foreground_only(self):
        self.mouse.position = (1210,665)
        with patch.object(live.win32gui,'ScreenToClient',return_value=(960,540)), \
             patch.object(live.win32api,'mouse_event') as send:
            self.native.training_turn('right', self.guard)
            self.native.training_turn('left_small', self.guard)
            self.assertEqual([call.args for call in send.call_args_list],
                             [(1,100,0,0,0),(1,-25,0,0,0)])
            self.focus.return_value = 93
            with self.assertRaises(RuntimeError):
                self.native.training_turn('right', self.guard)
            self.assertEqual(send.call_count,2)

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
