from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from src.config import GAME_EXE
from src.game_start import TAPTAP_URL, request_start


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

    def test_protocol_error_does_not_retry(self):
        self.install()
        with self.assertRaises(RuntimeError):
            request_start(self.desktop, (), lambda url: self.sent.append(url))
        self.assertEqual(self.sent, [TAPTAP_URL])
