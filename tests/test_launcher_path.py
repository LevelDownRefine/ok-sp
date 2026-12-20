import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from src import launcher


class LauncherPathTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cache = self.root / "configs" / "official_launcher.txt"
        self.enterContext(patch.object(launcher, "CACHE", self.cache))
        self.enterContext(patch.dict(os.environ, {"OK_SP_LAUNCHER_PATH": ""}))
        self.verify = self.enterContext(
            patch.object(launcher, "_official", return_value=True)
        )
        self.reg = MagicMock()
        self.enterContext(patch.dict(sys.modules, {"winreg": self.reg}))
        self.reg.REG_SZ = 1
        self.reg.REG_EXPAND_SZ = 2
        self.reg.OpenKey.side_effect = [
            FileNotFoundError(),
            MagicMock(),
            FileNotFoundError(),
            FileNotFoundError(),
        ]
        self.values = {}
        self.reg.QueryValueEx.side_effect = self.read_value

    def read_value(self, key, name):
        if name not in self.values:
            raise FileNotFoundError
        return self.values[name], 1

    def exe(self, folder):
        path = self.root / folder / "Launcher.exe"
        path.parent.mkdir()
        path.touch()
        return path

    def test_exact_key_and_folder_win_over_icon_and_cache(self):
        installed = self.exe("游戏 目录")
        icon = self.exe("icon")
        launcher._cache_path(self.exe("old"))
        self.values.update(InstallLocation=str(installed.parent), DisplayIcon=str(icon))
        self.assertEqual(launcher.launcher_path(), installed)
        self.assertEqual(self.cache.read_text("utf8"), str(installed))
        self.assertEqual(self.reg.OpenKey.call_count, 4)
        for call in self.reg.OpenKey.call_args_list:
            self.assertTrue(call.args[1].endswith(r"Uninstall\SilverPalaceLauncherCN"))
        self.reg.EnumKey.assert_not_called()
        self.verify.assert_called_once_with(installed)

    def test_quoted_icon_with_index(self):
        icon = self.exe("with, comma")
        self.values["DisplayIcon"] = f'"{icon}",-1'
        self.assertEqual(launcher.launcher_path(), icon)

    def test_cache_is_reverified(self):
        path = self.exe("cached")
        launcher._cache_path(path)
        self.assertEqual(launcher.launcher_path(), path)
        self.verify.assert_called_once_with(path)

    def test_rejected_candidate_is_not_cached(self):
        self.values["DisplayIcon"] = str(self.exe("unsigned"))
        self.verify.return_value = False
        with self.assertRaises(RuntimeError):
            launcher.launcher_path()
        self.assertFalse(self.cache.exists())

    def test_corrupt_cache_does_not_launch(self):
        self.cache.parent.mkdir()
        self.cache.write_bytes(b"\xff")
        with self.assertLogs("src.launcher"), self.assertRaises(RuntimeError):
            launcher.launcher_path()
        self.verify.assert_not_called()

    def test_override_remains_first(self):
        path = self.exe("manual")
        os.environ["OK_SP_LAUNCHER_PATH"] = str(path)
        self.assertEqual(launcher.launcher_path(), path)
        self.verify.assert_called_once_with(path)
        self.reg.OpenKey.assert_not_called()

    def test_rejected_override_does_not_fall_back(self):
        path = self.exe("manual")
        os.environ["OK_SP_LAUNCHER_PATH"] = str(path)
        self.verify.return_value = False
        with self.assertRaisesRegex(RuntimeError, "未通过签名"):
            launcher.launcher_path()
        self.reg.OpenKey.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_cache_write_failure_is_nonfatal(self):
        self.cache.parent.touch()
        path = self.exe("installed")
        self.values["InstallLocation"] = str(path.parent)
        with self.assertLogs("src.launcher"):
            self.assertEqual(launcher.launcher_path(), path)
