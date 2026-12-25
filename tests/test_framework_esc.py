import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.daily_flow.actions import LeaseBusy, acquire_window_lease


@unittest.skipUnless(sys.platform == 'win32', '需要 Windows OK 运行环境')
class FrameworkEscTest(unittest.TestCase):
    def setUp(self):
        from ok import og
        from src.tasks.BaseSPTask import BaseSPTask
        from src.windows import 地产前台键鼠

        self.executor = SimpleNamespace(scene=None, paused=False, check_enabled=Mock(),
                                        reset_scene=Mock(), is_executor_thread=lambda: True)
        self.task = self.executor.current_task = BaseSPTask(executor=self.executor, app=None)
        self.enterContext(patch.object(og, 'executor', self.executor))
        self.executor.interaction = 地产前台键鼠(None)

    def test_framework_interval_on_both_sessions(self):
        from src.child_session_runtime import ChildSessionAdapter

        for adapter in (self.executor.interaction, object.__new__(ChildSessionAdapter)):
            with self.subTest(adapter=type(adapter)):
                self.task.last_click_time = 0
                self.executor.interaction = adapter
                driver = Mock()
                driver.hwnd_window.visible_monitors = [driver]
                driver.send_reward_esc.side_effect = lambda guard: guard()
                adapter.foreground_input = Mock(return_value=driver)
                self.assertTrue(self.task.send_key('esc', interval=2))
                self.assertFalse(self.task.send_key('esc', interval=2))
                driver.check.assert_called_once()
                driver.on_destroy.assert_called_once()
                self.assertEqual(driver.hwnd_window.visible_monitors, [])

    def test_reject_before_opening_driver(self):
        adapter = self.executor.interaction
        adapter.foreground_input = Mock()
        with self.assertRaises(ValueError):
            adapter.send_key('f10')
        with acquire_window_lease(), self.assertRaises(LeaseBusy):
            adapter.send_key('esc')
        self.executor.paused = True
        with self.assertRaises(RuntimeError):
            adapter.send_key('esc')
        self.executor.paused = False
        self.executor.is_executor_thread = lambda: False
        with self.assertRaises(RuntimeError):
            adapter.send_key('esc')
        adapter.foreground_input.assert_not_called()

    def test_session_switch_cancels_and_releases_driver(self):
        driver = Mock()
        driver.hwnd_window.visible_monitors = [driver]

        def switch(guard):
            self.executor.interaction = None
            guard()

        driver.send_reward_esc.side_effect = switch
        self.executor.interaction.foreground_input = Mock(return_value=driver)
        with self.assertRaisesRegex(RuntimeError, '会话已切换'):
            self.task.send_key('esc')
        driver.on_destroy.assert_called_once()
        self.assertEqual(driver.hwnd_window.visible_monitors, [])
