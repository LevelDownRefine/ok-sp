import sys
import unittest
from unittest.mock import Mock, call, patch

from src import child_session_agent as agent


class LauncherClickTests(unittest.TestCase):
    def setUp(self):
        self.gui, self.api, self.user32 = Mock(), Mock(), Mock()
        self.point = (420, 320)
        self.gui.GetForegroundWindow.return_value = 7
        self.gui.GetCursorPos.return_value = self.point
        self.gui.WindowFromPoint.return_value = 7
        self.gui.IsIconic.return_value = False
        self.enterContext(
            patch.dict(
                sys.modules, win32api=self.api, win32gui=self.gui, win32con=Mock()
            )
        )
        self.enterContext(
            patch.object(agent, "ctypes", Mock(windll=Mock(user32=self.user32)))
        )
        self.enterContext(
            patch.object(agent, "_root_window", side_effect=lambda hwnd: hwnd)
        )
        self.keys = self.enterContext(
            patch.object(agent, "_pressed_vks", return_value=set())
        )
        self.enterContext(patch.object(agent.time, "sleep"))

    def assert_stopped(self, reason):
        with self.assertRaisesRegex(RuntimeError, reason):
            agent._click_launcher_button(7, self.point)
        self.user32.mouse_event.assert_not_called()

    def test_f10_before_move(self):
        self.keys.return_value = {agent.F10_VK}
        self.assert_stopped("F10")
        self.api.SetCursorPos.assert_not_called()

    def test_f10_after_move(self):
        self.keys.side_effect = [set(), {agent.F10_VK}]
        self.assert_stopped("F10")
        self.api.SetCursorPos.assert_called_once_with(self.point)

    def test_foreground_changed_after_move(self):
        self.gui.GetForegroundWindow.side_effect = [7, 7, 8]
        self.assert_stopped("not in front")

    def test_overlay_after_move(self):
        self.gui.WindowFromPoint.side_effect = [7, 8]
        self.assert_stopped("covered")

    def test_cursor_moved(self):
        self.gui.GetCursorPos.return_value = (1, 2)
        self.assert_stopped("cursor")

    def test_activation_failed(self):
        self.gui.GetForegroundWindow.return_value = 8
        self.gui.SetForegroundWindow.side_effect = RuntimeError("activation failed")
        self.assert_stopped("activation failed")
        self.api.SetCursorPos.assert_not_called()

    def test_one_click_after_both_checks(self):
        agent._click_launcher_button(7, self.point)
        self.assertEqual(self.keys.call_count, 2)
        self.assertEqual(
            self.user32.mouse_event.call_args_list,
            [call(2, 0, 0, 0, 0), call(4, 0, 0, 0, 0)],
        )
