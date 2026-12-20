from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.config import GAME_EXE
from src.game_start import LauncherPlay, LauncherWindow, TAPTAP_URL, native_launcher, request_start


class GameStartTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.desktop = Path(temp.name)
        self.shortcut = self.desktop / '白银之城.url'
        self.sent = []

    def install(self, url=TAPTAP_URL):
        self.shortcut.write_text('[InternetShortcut]\nURL=' + url + '\nIconIndex=0', encoding='utf-16')

    def start(self, *processes):
        return request_start(self.desktop, processes, lambda url: self.sent.append(url) or True)

    def test_only_fixed_taptap_target(self):
        self.install()
        self.start()
        self.assertEqual(self.sent, [TAPTAP_URL])

    def test_bad_shortcuts_never_dispatch(self):
        with self.assertRaises(RuntimeError):
            self.start()
        for url in ('file:///x', TAPTAP_URL.replace('754910', '1'), TAPTAP_URL + '&x=1',
                    TAPTAP_URL + '\nURL=other', TAPTAP_URL.replace('true', 'false')):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                self.install(url)
                self.start()
        self.assertFalse(self.sent)

    def test_existing_game_or_launcher_is_not_started_twice(self):
        self.install()
        for name, path in ((GAME_EXE.upper(), None), ('launcher.exe', 'D:/TapTap/PC Games/754910/taptap/Launcher.exe')):
            self.start(SimpleNamespace(info={'name': name}, exe=lambda: path))
        self.assertFalse(self.sent)

    def test_matching_native_install_starts_signed_launcher_not_client(self):
        root = self.desktop / 'SilverPalaceLauncherCN'
        game = root / 'Silver Palace' / 'SilverPalace' / 'Binaries' / 'Win64' / GAME_EXE
        game.parent.mkdir(parents=True)
        game.touch()
        launcher = root / 'Launcher.exe'
        launcher.touch()
        unrelated = self.desktop / GAME_EXE
        unrelated.touch()
        self.assertIsNone(native_launcher(unrelated))
        dispatch = Mock(return_value=True)
        with patch('src.game_start.trusted_native_launcher', return_value=True) as check:
            request_start(self.desktop, (), Mock(), game_path=str(game), open_launcher=dispatch)
            check.assert_called_once_with(launcher)
            dispatch.assert_called_once_with(launcher)
        dispatch.reset_mock()
        with patch('src.game_start.trusted_native_launcher', return_value=False):
            with self.assertRaisesRegex(RuntimeError, '签名'):
                request_start(self.desktop, (), Mock(), game_path=str(game), open_launcher=dispatch)
            dispatch.assert_not_called()

    def test_reuses_native_launcher_process_with_no_window(self):
        proc = SimpleNamespace(info={'name': 'SilverPalaceLauncherCN.exe'})
        self.assertIn('启动器', self.start(proc))
        self.assertFalse(self.sent)

    def test_protocol_error_does_not_retry(self):
        self.install()
        with self.assertRaises(RuntimeError):
            request_start(self.desktop, (), lambda url: self.sent.append(url))
        self.assertEqual(self.sent, [TAPTAP_URL])


class LauncherPlayTest(unittest.TestCase):
    def setUp(self):
        launcher = Path('D:/Games/SilverPalaceLauncherCN/Launcher.exe')
        self.target = LauncherWindow(16, 17, .0, launcher, (1, 2, 3))
        self.play = LauncherPlay(launcher)
        self.foreground = self.enterContext(
            patch('src.game_start._foreground_launcher', return_value=self.target))
        self.game = self.enterContext(patch('src.game_start._game_process_present', return_value=False))
        self.signed = self.enterContext(patch('src.game_start.trusted_native_launcher', return_value=True))
        self.uia = Mock()
        self.api = SimpleNamespace(
            UIA_NamePropertyId='name', UIA_ControlTypePropertyId='type', UIA_ButtonControlTypeId='Button',
            UIA_WindowIsModalPropertyId='modal', TreeScope_Descendants='descendants',
            UIA_InvokePatternId='invoke', IUIAutomationInvokePattern='InvokePattern',
        )
        self.runner = self.enterContext(
            patch('src.game_start._run_uia', side_effect=lambda fn: fn(self.uia, self.api)))
        self.element = self.uia.ElementFromHandle.return_value
        self.element.CurrentProcessId = self.target.pid
        self.element.CurrentIsEnabled = True
        self.element.FindFirst.return_value = None
        self.matches = self.element.FindAll.return_value
        self.matches.Length = 1
        self.button = self.matches.GetElement.return_value
        self.button.CurrentProcessId = self.target.pid
        self.button.CurrentName = '开始游戏'
        self.button.CurrentControlType = 'Button'
        self.button.CurrentIsEnabled = True
        self.button.CurrentIsOffscreen = False
        self.invoke = self.button.GetCurrentPattern.return_value.QueryInterface.return_value.Invoke

    def test_one_exact_official_button_is_invoked_once(self):
        self.assertEqual(self.play.poll(lambda: False), 'invoked')
        self.uia.ElementFromHandle.assert_called_once_with(self.target.hwnd)
        self.uia.CreatePropertyCondition.assert_any_call('name', '开始游戏')
        self.signed.assert_called_once_with(self.target.exe)
        self.assertIsNone(self.play.poll(lambda: False))
        self.invoke.assert_called_once_with()

    def test_not_update_login_or_continue_even_if_provider_returns_them(self):
        for name in ('更新', '登录', '继续', '开始游戏…'):
            with self.subTest(name=name):
                self.play._next_poll = 0.0
                self.button.CurrentName = name
                self.assertIsNone(self.play.poll(lambda: False))
        self.invoke.assert_not_called()

    def test_not_hidden_disabled_ambiguous_modal_or_another_pid(self):
        for target, key, invalid in (
            (self.button, 'CurrentIsOffscreen', True),
            (self.button, 'CurrentIsEnabled', False),
            (self.button, 'CurrentProcessId', 19),
            (self.matches, 'Length', 2),
            (self.element.FindFirst, 'return_value', object()),
        ):
            with self.subTest(key=key), patch.object(target, key, invalid):
                self.play._next_poll = 0.0
                self.assertIsNone(self.play.poll(lambda: False))
        self.invoke.assert_not_called()

    def test_no_invoke_after_focus_is_lost_or_cancelled(self):
        self.foreground.side_effect = [self.target, self.target, self.target, None]
        self.assertIsNone(self.play.poll(lambda: False))
        self.play._next_poll = 0.0
        self.assertIsNone(self.play.poll(lambda: True))
        self.invoke.assert_not_called()

    def test_no_inspection_when_game_exists_or_signature_is_wrong(self):
        self.game.return_value = True
        self.assertIsNone(self.play.poll(lambda: False))
        self.play._next_poll = 0.0
        self.game.return_value = False
        self.signed.return_value = False
        self.assertEqual(self.play.poll(lambda: False), 'manual')
        self.runner.assert_not_called()

    def test_missing_invoke_pattern_cannot_click(self):
        self.button.GetCurrentPattern.return_value = None
        self.assertIsNone(self.play.poll(lambda: False))
        self.invoke.assert_not_called()

    def test_uncertain_invoke_is_never_retried(self):
        self.invoke.side_effect = RuntimeError('no response')
        self.assertEqual(self.play.poll(lambda: False), 'uncertain')
        self.play._next_poll = 0.0
        self.assertIsNone(self.play.poll(lambda: False))
        self.invoke.assert_called_once_with()
