import os
import sys
import unittest
from itertools import chain, repeat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import numpy as np

from src import child_session_agent as agent
from src import launcher
from src.daily_flow.window_retry import WindowTemporarilyBlocked


class LauncherTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "需要 Windows 和 OK 运行库")
    def test_window_retry_does_not_start_game_twice(self):
        from src.tasks import LauncherTask as module

        executor = Mock(paused=False)
        executor.exit_event.wait.return_value = False
        executor.connected.side_effect = [False, True]
        executor.next_frame.return_value = np.zeros((720, 1280, 3), np.uint8)
        task = module.LauncherTask(executor, Mock())
        with (
            patch.object(module, "game_running", return_value=False),
            patch.object(task, "_start_game") as start,
            patch.object(task, "_wait_for_game", return_value="SilverPalace "),
            patch.object(module, "focus_game"),
            patch.object(module, "enter_game") as enter,
            patch.object(task, "log_info"),
            patch.object(
                task,
                "ensure_capture",
                side_effect=[Exception("Cannot find window"), None],
            ),
        ):
            task.run()
        start.assert_called_once()
        enter.assert_called_once()
        executor.device_manager.refresh.assert_called_once()
        executor.sleep.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "需要 Windows 和 OK 运行库")
    def test_exit_after_daily_also_exits_on_launcher_failure(self):
        from src.tasks import LauncherTask as module

        daily = Mock(enabled=True, exit_after_task=True)
        task = module.LauncherTask(Mock(onetime_tasks=[daily]), Mock())
        with (
            patch.object(module, "game_running", side_effect=RuntimeError("failed")),
            patch.object(module, "communicate") as events,
            patch.object(task, "log_error"),
            self.assertRaises(module.FinishedException),
        ):
            task.run()
        events.quit.emit.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "需要 Windows 和 OK 运行库")
    def test_running_game_skips_launcher(self):
        from src.tasks import LauncherTask as module

        task = module.LauncherTask(Mock(), Mock())
        with (
            patch.object(module, "game_running", return_value=True),
            patch.object(module, "_launcher_control") as control,
        ):
            task._start_game()
            control.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "需要 Windows 和 OK 运行库")
    def test_cold_start_opens_once_and_waits_for_ready(self):
        from src.tasks import LauncherTask as module

        task = module.LauncherTask(Mock(), Mock())
        missing = {"launcher_found": False}
        ready = {"launcher_found": True, "hwnd": 7, "startable": True}
        with (
            patch.object(task, "_sleep_for_window_poll"),
            patch.object(module, "game_running", return_value=False),
            patch.object(module, "launcher_path", return_value=Path("Launcher.exe")),
            patch.object(module, "execute", return_value=True) as spawn,
            patch.object(module, "restore", return_value=False),
            patch.object(module, "_launcher_control") as control,
        ):
            control.side_effect = [
                missing,
                missing,
                dict(ready, startable=False),
                ready,
                {"invoked": True},
            ]
            task._start_game()
            spawn.assert_called_once_with(
                "Launcher.exe", start_method=module.WINDOWS_START_METHOD_OS_STARTFILE
            )
            self.assertEqual(control.call_args_list, [call()] * 4 + [call(invoke=True)])

    def test_unsigned_launcher_rejected_from_every_source(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "Launcher.exe"
            path.touch()
            cache = Path(folder) / "cached.txt"
            for source in ("override", "registry", "cache"):
                if source == "cache":
                    cache.write_text(str(path), encoding="utf8")
                with (
                    self.subTest(source=source),
                    patch.dict(
                        os.environ,
                        OK_SP_LAUNCHER_PATH=str(path) if source == "override" else "",
                    ),
                    patch.object(launcher, "CACHE", cache),
                    patch.object(
                        launcher,
                        "_registered_paths",
                        return_value=[path] if source == "registry" else [],
                    ),
                    patch.object(
                        launcher,
                        "verify_launcher",
                        side_effect=RuntimeError("invalid signature"),
                    ) as verify,
                    self.assertRaises(RuntimeError),
                ):
                    launcher.launcher_path()
                verify.assert_called_once_with(path)

    def test_stop_or_overlay_after_move_prevents_mouse_down(self):
        point = (420, 320)
        for reason in ("F10", "covered"):
            gui, user32 = Mock(), Mock()
            gui.GetForegroundWindow.return_value = 7
            gui.GetCursorPos.return_value = point
            gui.WindowFromPoint.side_effect = [7, 8 if reason == "covered" else 7]
            with (
                self.subTest(reason=reason),
                patch.dict(sys.modules, win32api=Mock(), win32gui=gui, win32con=Mock()),
                patch.object(agent, "ctypes", Mock(windll=Mock(user32=user32))),
                patch.object(agent, "_root_window", side_effect=int),
                patch.object(
                    agent, "_pressed_vks", side_effect=[set(), {agent.F10_VK}]
                ),
                patch.object(agent.time, "sleep"),
                self.assertRaisesRegex(RuntimeError, reason),
            ):
                agent._click_launcher_button(7, point)
            user32.mouse_event.assert_not_called()

    def test_running_game_skips_login_outside_title_screen(self):
        task, interaction = Mock(), Mock()
        driver = interaction.foreground_input.return_value
        driver.size = (2560, 1440)
        driver.hwnd_window.visible_monitors = [driver]
        task.executor._last_frame_time = 1
        task.next_frame.return_value = np.zeros((1440, 2560, 3), np.uint8)
        with (
            patch(
                "src.child_session_runtime._title_entry_snapshot", return_value=False
            ) as title,
            patch("src.child_session_runtime._task_start_page") as home,
        ):
            launcher.enter_game(interaction, task, already_running=True)
        self.assertEqual(title.call_args.args[0].shape[:2], (1080, 1920))
        home.assert_not_called()
        driver.click_client.assert_not_called()
        task.sleep.assert_not_called()

    def test_login_recovers_focus_retries_title_and_confirms_home(self):
        task, interaction = Mock(), Mock()
        driver = interaction.foreground_input.return_value
        driver.hwnd_window.visible_monitors = [driver]
        driver.size = (1280, 720)
        task.executor._last_frame_time = 0

        def capture():
            task.executor._last_frame_time += 1
            return np.zeros((720, 1280, 3), np.uint8)

        task.next_frame.side_effect = capture
        driver.click_client.side_effect = lambda action, point, guard: guard()
        driver.check.side_effect = chain(
            [WindowTemporarilyBlocked("focus")], repeat(None)
        )

        def elapsed():
            return sum(c.args[0] for c in task.sleep.call_args_list)

        with (
            patch.object(launcher.time, "monotonic", side_effect=elapsed),
            patch(
                "src.child_session_runtime._title_entry_snapshot", return_value=True
            ) as title,
            patch(
                "src.child_session_runtime._task_start_page",
                side_effect=lambda *_: "reward_home" if elapsed() >= 35 else None,
            ) as home,
        ):
            launcher.enter_game(interaction, task, already_running=False)
        for check in (title, home):
            for args, _ in check.call_args_list:
                self.assertEqual(args[0].shape[:2], (1080, 1920))
        self.assertEqual(driver.click_client.call_count, 2)
        self.assertEqual(driver.hwnd_window.visible_monitors, [])
