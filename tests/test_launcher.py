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
    def test_running_game_skips_launcher(self):
        with (
            patch.object(launcher, "game_running", return_value=True),
            patch.object(launcher, "_launcher_control") as control,
        ):
            launcher.start_game()
            control.assert_not_called()

    def test_cold_start_opens_once_and_waits_for_ready(self):
        missing = {"launcher_found": False}
        ready = {"launcher_found": True, "hwnd": 7, "startable": True}
        with (
            patch.object(launcher, "game_running", return_value=False),
            patch.object(launcher, "launcher_path", return_value=Path("Launcher.exe")),
            patch.object(launcher.subprocess, "Popen") as spawn,
            patch.object(launcher.time, "sleep"),
            patch.object(launcher, "restore", return_value=False),
            patch.object(launcher, "_launcher_control") as control,
        ):
            control.side_effect = [
                missing,
                missing,
                dict(ready, startable=False),
                ready,
                {"invoked": True},
            ]
            launcher.start_game()
            spawn.assert_called_once()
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
                    patch.object(launcher, "_official", return_value=False) as verify,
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


class TitleHarness:
    """enter_game 的离线替身：模拟时钟、每次新帧（递增捕获时间、新数组）、标题页与主界面。

    driver.check 按语义位置注入异常：start（首次检查）、after_delay（标题页 3 秒复核后）、
    before_home（同一主界面连续两帧后的确认前）。
    """

    def __init__(self, size=(1280, 720), *, title_until=None, home_at=None,
                 home_after_click=5.0, already_running=False):
        self.task, self.interaction = Mock(), Mock()
        self.driver = driver = self.interaction.foreground_input.return_value
        driver.size = size
        driver.hwnd_window.visible_monitors = [driver]
        self.task.executor._last_frame_time = 0
        self.task.next_frame.side_effect = self.capture
        self.task.sleep.side_effect = lambda s: self.events.append(("sleep", s))
        self.task.log_info.side_effect = self.log
        driver.check.side_effect = self.check
        driver.click_client.side_effect = self.click
        self.size = size
        self.title_until = title_until
        self.home_at = home_at
        self.home_after_click = home_after_click
        self.already_running = already_running
        self.events = []
        self.clicks = []
        self.faults = {}
        self.click_faults = []
        self.blocked_between = None
        self.title_logged = False
        self.pages = []

    def now(self):
        return sum(e[1] for e in self.events if e[0] == "sleep")

    def log(self, message):
        self.events.append(("log", message))
        if "识别到标题页" in message:
            self.title_logged = True

    def capture(self):
        self.task.executor._last_frame_time += 1
        self.events.append(("frame", self.now()))
        return np.zeros((self.size[1], self.size[0], 3), np.uint8)

    def position(self):
        last = self.events[-1] if self.events else None
        if not any(e[0] == "check" for e in self.events):
            return "start"
        if self.title_logged and last == ("sleep", 3):
            self.title_logged = False
            return "after_delay"
        if (len(self.pages) >= 2 and self.pages[-1] and self.pages[-1] == self.pages[-2]
                and last and last[0] == "page"):
            return "before_home"
        return None

    def check(self):
        where = self.position()
        self.events.append(("check", self.now()))
        if self.blocked_between and self.blocked_between[0] <= self.now() < self.blocked_between[1]:
            self.events.append(("blocked", self.now()))
            raise WindowTemporarilyBlocked("focus")
        pending = self.faults.get(where)
        if pending:
            error = pending.pop(0)
            self.events.append(("fault", where))
            raise error

    def title(self, frame, task):
        if self.title_until is not None:
            return self.now() < self.title_until
        return not self.clicks

    def home(self, frame, task):
        if self.home_at is not None:
            ready = self.now() >= self.home_at
        else:
            ready = bool(self.clicks) and self.now() >= self.clicks[-1] + self.home_after_click
        page = "reward_home" if ready else None
        self.pages.append(page)
        self.events.append(("page", page))
        return page

    def click(self, action, point, guard):
        guard()
        if self.click_faults:
            self.events.append(("fault", "click"))
            raise self.click_faults.pop(0)
        self.clicks.append(self.now())
        self.events.append(("click", self.now()))

    def run(self):
        """返回 enter_game 抛出的异常；正常返回时为 None。"""
        with (
            patch.object(launcher.time, "monotonic", side_effect=self.now),
            patch(
                "src.child_session_runtime._title_entry_snapshot", side_effect=self.title
            ) as title,
            patch(
                "src.child_session_runtime._task_start_page", side_effect=self.home
            ) as home,
        ):
            try:
                launcher.enter_game(
                    self.interaction, self.task, already_running=self.already_running
                )
            except Exception as exc:  # noqa: BLE001 - 由测试断言判断
                self.error = exc
            else:
                self.error = None
        self.shapes = {
            args[0].shape[:2] for m in (title, home) for args, _ in m.call_args_list
        }
        return self.error


class EnterGameFocusTests(unittest.TestCase):
    """#107：标题页等待期间短暂失焦与硬停止。"""

    SIZES = ((1280, 720), (1920, 1080), (2560, 1440))

    def assert_clean(self, h):
        self.assertLessEqual(h.shapes, {(1080, 1920)})
        # 每次取帧前，最近一次窗口检查必须已通过，且检查后没有再等待。
        for i, event in enumerate(h.events):
            if event[0] != "frame":
                continue
            prior = [e for e in h.events[:i] if e[0] in ("check", "sleep", "fault", "blocked")]
            self.assertTrue(prior and prior[-1][0] == "check", f"取帧前未重新核对窗口：{i}")
        self.assertEqual(h.driver.hwnd_window.visible_monitors, [])

    def assert_checked_before_frames_after_block(self, h):
        """遮挡后，下一次取帧之前必须有一次通过的窗口检查。"""
        events = h.events
        for i, event in enumerate(events):
            if event[0] not in ("fault", "blocked"):
                continue
            later = events[i + 1:]
            frames = [j for j, e in enumerate(later) if e[0] == "frame"]
            if not frames:
                continue
            before = later[: frames[0]]
            passed = [
                k for k, e in enumerate(before)
                if e[0] == "check"
                and not (k + 1 < len(before) and before[k + 1][0] in ("fault", "blocked"))
            ]
            self.assertTrue(passed, f"恢复后未先核对窗口即取帧：{event}")

    def test_baseline_without_interruption_clicks_once(self):
        for size in self.SIZES:
            with self.subTest(size=size):
                h = TitleHarness(size)
                self.assertIsNone(h.run())
                self.assertEqual(len(h.clicks), 1)
                self.assert_clean(h)

    def test_brief_block_at_each_position_resumes_with_single_click(self):
        for size in self.SIZES:
            for where in ("start", "after_delay", "before_home"):
                with self.subTest(size=size, where=where):
                    h = TitleHarness(size)
                    h.faults[where] = [WindowTemporarilyBlocked("focus")]
                    self.assertIsNone(h.run())
                    self.assertIn(("fault", where), h.events)
                    self.assertEqual(len(h.clicks), 1)
                    self.assert_clean(h)
                    self.assert_checked_before_frames_after_block(h)

    def test_block_before_home_discards_previous_page(self):
        h = TitleHarness()
        h.faults["before_home"] = [WindowTemporarilyBlocked("focus")]
        self.assertIsNone(h.run())
        fault = h.events.index(("fault", "before_home"))
        pages = [e[1] for e in h.events[fault:] if e[0] == "page"]
        # 遮挡前的主界面识别作废，恢复后要再读两帧新画面才确认。
        self.assertGreaterEqual(len(pages), 2)
        self.assertTrue(all(pages[:2]))

    def test_title_left_during_block_is_not_clicked(self):
        # 3 秒复核后失焦；失焦期间游戏自行离开标题页，恢复后不得再点击。
        h = TitleHarness(title_until=5, home_at=12)
        h.blocked_between = (3, 10)
        self.assertIsNone(h.run())
        self.assertIn(("blocked", 3), h.events)
        self.assertEqual(h.clicks, [])
        h.driver.click_client.assert_not_called()
        self.assert_clean(h)

    def test_title_still_shown_after_block_is_rechecked_on_new_frame(self):
        h = TitleHarness()
        h.blocked_between = (3, 10)
        self.assertIsNone(h.run())
        self.assertEqual(len(h.clicks), 1)
        self.assertGreaterEqual(h.clicks[0], 10)
        click = h.events.index(("click", h.clicks[0]))
        last_block = max(i for i, e in enumerate(h.events) if e[0] == "blocked")
        frames = [e for e in h.events[last_block:click] if e[0] == "frame"]
        # 恢复后至少取了判断标题页的新帧和 3 秒复核帧，再加点击前守卫帧。
        self.assertGreaterEqual(len(frames), 3)

    def test_persistent_block_respects_original_deadline(self):
        from src.child_session_runtime import TITLE_LOAD_TIMEOUT

        for start in (0, 3):
            with self.subTest(start=start):
                h = TitleHarness(title_until=10**6)
                h.blocked_between = (start, 10**6)
                error = h.run()
                self.assertIsInstance(error, RuntimeError)
                self.assertNotIsInstance(error, WindowTemporarilyBlocked)
                self.assertIn("未确认大世界或主菜单", str(error))
                self.assertEqual(h.clicks, [])
                self.assertLessEqual(h.now(), TITLE_LOAD_TIMEOUT + 3)
                self.assertGreaterEqual(h.now(), TITLE_LOAD_TIMEOUT)
                self.assert_clean(h)

    def test_repeated_blocks_do_not_reset_click_budget_or_deadline(self):
        from src.child_session_runtime import TITLE_LOAD_TIMEOUT

        h = TitleHarness(title_until=10**6, home_at=10**6)
        h.faults["after_delay"] = [WindowTemporarilyBlocked("focus")] * 3
        error = h.run()
        self.assertIsInstance(error, RuntimeError)
        self.assertIn("未确认大世界或主菜单", str(error))
        self.assertEqual(len(h.clicks), 2)
        self.assertGreaterEqual(h.clicks[1] - h.clicks[0], 10)
        self.assertLessEqual(h.now(), TITLE_LOAD_TIMEOUT + 3)

    def test_block_during_click_counts_attempt_and_does_not_reclick_at_once(self):
        # 点击过程中失焦：派发结果不明，计入次数，恢复后不立即补点。
        h = TitleHarness(title_until=10**6, home_at=10**6)
        h.click_faults = [WindowTemporarilyBlocked("covered")]
        error = h.run()
        self.assertIsInstance(error, RuntimeError)
        self.assertNotIsInstance(error, WindowTemporarilyBlocked)
        fault = next(i for i, e in enumerate(h.events) if e == ("fault", "click"))
        fault_time = max(e[1] for e in h.events[:fault] if e[0] in ("sleep", "check"))
        self.assertEqual(len(h.clicks), 1)  # 两次尝试：一次结果不明，一次成功
        self.assertGreaterEqual(h.clicks[0] - fault_time, 10)
        self.assertEqual(h.driver.click_client.call_count, 2)

    def test_block_during_click_then_title_leaves_never_reclicks(self):
        h = TitleHarness(title_until=6, home_at=20)
        h.click_faults = [WindowTemporarilyBlocked("covered")]
        self.assertIsNone(h.run())
        self.assertEqual(h.driver.click_client.call_count, 1)
        self.assertEqual(h.clicks, [])

    def test_hard_stops_propagate_immediately(self):
        from src.daily_flow.window_retry import INTERRUPTIONS, hard_stop

        stops = (
            lambda: hard_stop("按下 F10，停止本次前台操作"),
            lambda: hard_stop("窗口失焦时检测到手动按键或鼠标，停止输入。"),
            lambda: RuntimeError("窗口、进程或客户区发生变化，已停止输入。"),
        )
        try:
            for where in ("start", "after_delay", "before_home", "paused"):
                for make in stops:
                    error = make()
                    with self.subTest(where=where, error=str(error)):
                        h = TitleHarness()
                        if where == "paused":
                            h.faults["start"] = [WindowTemporarilyBlocked("focus")]
                            h.blocked_between = None
                            original = h.check

                            def check(h=h, original=original, error=error):
                                if any(e[0] == "fault" for e in h.events):
                                    h.events.append(("check", h.now()))
                                    raise error
                                original()

                            h.driver.check.side_effect = check
                        else:
                            h.faults[where] = [error]
                        before_click = where in ("start", "after_delay", "paused")
                        got = h.run()
                        self.assertIs(got, error)
                        last_check = max(
                            i for i, e in enumerate(h.events) if e[0] == "check"
                        )
                        # 硬停止后不再等待、取帧或点击。
                        self.assertEqual(
                            [e for e in h.events[last_check + 1:] if e[0] != "fault"], []
                        )
                        self.assertEqual(len(h.clicks), 0 if before_click else 1)
                        self.assertEqual(h.driver.hwnd_window.visible_monitors, [])
        finally:
            INTERRUPTIONS.clear()

    def test_hard_stop_inside_click_guard_propagates(self):
        h = TitleHarness()
        h.click_faults = [RuntimeError("光标偏移，停止点击。")]
        error = h.run()
        self.assertEqual(str(error), "光标偏移，停止点击。")
        self.assertEqual(h.driver.click_client.call_count, 1)
        self.assertEqual(h.driver.hwnd_window.visible_monitors, [])

    def test_running_game_on_title_resumes_after_block(self):
        for size in self.SIZES:
            with self.subTest(size=size):
                h = TitleHarness(size, already_running=True)
                h.faults["start"] = [WindowTemporarilyBlocked("focus")]
                self.assertIsNone(h.run())
                self.assertEqual(len(h.clicks), 1)
                self.assert_clean(h)

    def test_running_game_off_title_returns_without_input(self):
        for size in self.SIZES:
            with self.subTest(size=size):
                h = TitleHarness(size, title_until=0, already_running=True)
                self.assertIsNone(h.run())
                h.driver.click_client.assert_not_called()
                self.assertFalse(any(e[0] == "page" for e in h.events))
