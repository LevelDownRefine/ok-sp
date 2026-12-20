import sys
import unittest
from unittest.mock import Mock, patch

from src import launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.running = self.enterContext(
            patch.object(launcher, "game_running", return_value=False)
        )
        self.control = self.enterContext(patch.object(launcher, "_launcher_control"))
        self.enterContext(patch.object(launcher.time, "sleep"))
        self.enterContext(patch.object(launcher, "restore", return_value=False))
        self.ready = dict(launcher_found=True, hwnd=7, startable=True)

    def test_running_bypasses_launcher(self):
        self.running.return_value = True
        launcher.start_game()
        self.control.assert_not_called()

    def test_new_game_waits_for_stable_window(self):
        windows = Mock()
        windows.connect_game.return_value = {"windows": {}}
        with (
            patch.dict(sys.modules, {"src.windows": windows}),
            patch.object(launcher, "start_game"),
            patch.object(launcher, "install_task_entry"),
            patch.object(launcher.time, "monotonic", side_effect=range(100)),
            patch.object(
                launcher,
                "game_geometry",
                side_effect=[None, (7, 800, 600)] + [(8, 800, 600)] * 5,
            ) as geometry,
        ):
            self.assertIs(launcher.connect_task(), windows.connect_game.return_value)
            self.assertEqual(geometry.call_count, 7)
        self.control.assert_not_called()

    def test_update_then_click_once(self):
        self.control.side_effect = [
            dict(self.ready, startable=False),
            self.ready,
            dict(invoked=True),
        ]
        launcher.start_game()
        self.assertEqual(self.control.call_count, 3)
        self.control.assert_called_with(invoke=True)

    def test_no_retry_on_failed_click(self):
        self.control.side_effect = [self.ready, dict(invoked=False, reason="covered")]
        with self.assertRaisesRegex(RuntimeError, "covered"):
            launcher.start_game()

    def test_ambiguous(self):
        self.control.return_value = dict(launcher_found=True, ambiguous=True)
        with self.assertRaises(RuntimeError):
            launcher.start_game()
        self.control.assert_called_once_with()

    def test_launch_only_once_even_if_window_is_slow(self):
        self.control.side_effect = [dict(launcher_found=False)] * 2 + [self.ready]
        self.running.side_effect = [False, False, False, False, True]
        with (
            patch.object(
                launcher, "launcher_path", return_value=launcher.Path("Launcher.exe")
            ),
            patch.object(launcher.subprocess, "Popen") as spawn,
        ):
            launcher.start_game()
            spawn.assert_called_once()
        self.assertEqual(self.control.call_count, 3)

    def test_timeout(self):
        with (
            patch.object(launcher.time, "monotonic", side_effect=[0, 601]),
            self.assertRaises(RuntimeError),
        ):
            launcher.start_game()

    def test_task_route_preserves_mode_and_number(self):
        import main

        windows = Mock()
        windows.connect_game.return_value = {"windows": {}}
        app = Mock()
        config = {"onetime_tasks": [["src.tasks.AutoEstateTask", "GameEstateTask"]]}
        argv = ["main.py", "--combat", "-t", "1"]
        with (
            patch.dict(
                sys.modules,
                {
                    "src.windows": windows,
                    "pyappify": Mock(is_package_install=lambda: False),
                },
            ),
            patch.dict(main.os.environ, {"OK_SP_GAME_EXE": ""}),
            patch.object(sys, "argv", argv),
            patch.object(main.os, "chdir"),
            patch.object(main, "ensure_task_admin") as admin,
            patch.object(main, "create_app", return_value=app),
            patch.object(launcher, "connect_task", return_value=config),
        ):
            main.main()
        self.assertEqual(argv, ["main.py", "-t", "1"])
        self.assertEqual(
            config["onetime_tasks"], [["src.tasks.CombatTask", "CombatTask"]]
        )
        if sys.platform == "win32":
            admin.assert_called_once_with()
        windows.choose.assert_not_called()
        app.start.assert_called_once()

    def test_missing_window_is_optional_but_duplicates_are_errors(self):
        from src.config import GAME_CLASS, GAME_EXE, game_window

        self.assertIsNone(game_window([], Mock(), allow_missing=True))
        with self.assertRaises(RuntimeError):
            game_window([], Mock())
        with self.assertRaises(RuntimeError):
            game_window(
                [(1, "SilverPalace", GAME_EXE, "")] * 2,
                Mock(return_value=GAME_CLASS),
                allow_missing=True,
            )

    @unittest.skipUnless(sys.platform == "win32", "Windows UAC")
    def test_admin_relaunch_preserves_arguments_and_exit_code(self):
        import ctypes
        import main
        import subprocess
        from pathlib import Path
        from win32com.shell import shell

        process = Mock()
        args = ["main.py", "--activities", "-t", "Task Name", "-e"]
        with (
            patch.object(sys, "argv", args),
            patch.object(ctypes.windll.shell32, "IsUserAnAdmin", return_value=False),
            patch.object(
                shell, "ShellExecuteEx", return_value={"hProcess": process}
            ) as run,
            patch("win32event.WaitForSingleObject") as wait,
            patch("win32process.GetExitCodeProcess", return_value=7),
            self.assertRaises(SystemExit) as exit_result,
        ):
            main.ensure_task_admin()
        self.assertEqual(exit_result.exception.code, 7)
        self.assertEqual(run.call_args.kwargs["lpVerb"], "runas")
        self.assertEqual(
            run.call_args.kwargs["lpParameters"],
            subprocess.list2cmdline([str(Path(main.__file__).resolve()), *args[1:]]),
        )
        wait.assert_called_once()
        process.Close.assert_called_once()

    def test_title_click_once_and_wait_for_two_home_frames(self):
        driver, task, interaction = Mock(), Mock(), Mock()
        driver.hwnd_window.visible_monitors = [driver]
        interaction.foreground_input.return_value = driver
        driver.click_client.side_effect = lambda action, point, guard: guard()
        with (
            patch("src.child_session_runtime._title_entry_snapshot", return_value=True),
            patch(
                "src.child_session_runtime._task_start_page",
                side_effect=[
                    None,
                    None,
                    "reward_home",
                    None,
                    "reward_home",
                    "reward_home",
                ],
            ),
        ):
            launcher.enter_game(interaction, task)
        driver.click_client.assert_called_once()
        self.assertEqual(task.sleep.call_count, 6)
        self.assertEqual(driver.hwnd_window.visible_monitors, [])

    def test_title_disappears_before_click(self):
        driver, task, interaction = Mock(), Mock(), Mock()
        driver.hwnd_window.visible_monitors = [driver]
        interaction.foreground_input.return_value = driver
        driver.click_client.side_effect = lambda action, point, guard: guard()
        with (
            patch(
                "src.child_session_runtime._title_entry_snapshot",
                side_effect=[True, True, False],
            ),
            patch("src.child_session_runtime._task_start_page", return_value=None),
            self.assertRaisesRegex(RuntimeError, "取消点击"),
        ):
            launcher.enter_game(interaction, task)
        self.assertEqual(driver.hwnd_window.visible_monitors, [])

    def test_waits_for_capture_before_start(self):
        executor = Mock()
        executor.connected.side_effect = [False, False, True]
        launcher.wait_for_capture(executor)
        self.assertEqual(executor.check_enabled.call_count, 3)

    def test_capture_timeout_stops_task(self):
        executor = Mock(interaction=None)
        with (
            patch.object(launcher.time, "monotonic", side_effect=[0, 1, 11]),
            self.assertRaisesRegex(RuntimeError, "连接超时"),
        ):
            launcher.wait_for_capture(executor)

    def test_login_recovers_after_focus_loss_without_clicking(self):
        from src.daily_flow.window_retry import WindowTemporarilyBlocked

        driver, task, interaction = Mock(), Mock(), Mock()
        driver.hwnd_window.visible_monitors = [driver]
        interaction.foreground_input.return_value = driver
        driver.check.side_effect = [
            WindowTemporarilyBlocked("focus"),
            None,
            None,
            None,
            None,
        ]
        with patch(
            "src.child_session_runtime._task_start_page", return_value="reward_home"
        ):
            launcher.enter_game(interaction, task)
        driver.click_client.assert_not_called()
        task.sleep.assert_any_call(3)

    def test_retry_only_once_on_persistent_title(self):
        driver, task, interaction = Mock(), Mock(), Mock()
        driver.hwnd_window.visible_monitors = [driver]
        interaction.foreground_input.return_value = driver
        driver.click_client.side_effect = lambda action, point, guard: guard()
        clock = [0]

        def advance(seconds):
            clock[0] += seconds

        task.sleep.side_effect = advance
        with (
            patch.object(launcher.time, "monotonic", side_effect=lambda: clock[0]),
            patch("src.child_session_runtime._title_entry_snapshot", return_value=True),
            patch("src.child_session_runtime._task_start_page", return_value=None),
            self.assertRaisesRegex(RuntimeError, "未确认大世界"),
        ):
            launcher.enter_game(interaction, task)
        self.assertEqual(driver.click_client.call_count, 2)
