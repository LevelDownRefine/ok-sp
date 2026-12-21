"""Regression: follow the packaged app entry through normal window binding."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import main
from src.config import GAME_CLASS, GAME_EXE

# 整个文件都在验证 Windows 窗口绑定：main.main() 会走到 src.windows / src.estate_live，
# 二者导入时就需要 pywin32、psutil 和 OK 运行库。Windows 上导入失败照常报错。
if sys.platform == 'win32':
    from src import estate_live as live, windows


@unittest.skipUnless(sys.platform == 'win32',
                     '需要 Windows：src.windows 与 src.estate_live 导入时依赖 pywin32、psutil 和 OK 运行库')
class WindowsStartupBindingTest(unittest.TestCase):
    def test_frozen_entry_uses_executable_directory(self):
        exe = Path("C:/mock/ok-sp.exe")
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", str(exe)), \
             patch("multiprocessing.freeze_support") as freeze, patch("os.chdir") as chdir, \
             patch.object(main, "startup_config", return_value=None) as startup:
            main.main()
        freeze.assert_called_once_with()
        chdir.assert_called_once_with(exe.parent)
        startup.assert_called_once_with(exe)

    def test_cli_daily_starts_with_hidden_launcher(self):
        with (
            patch.object(sys, "argv", ["main.py", "-t", "2"]),
            patch.dict(os.environ, OK_SP_GAME_EXE=""),
            patch("os.chdir"),
            patch("pyappify.is_package_install", return_value=False),
            patch.object(windows, "ensure_task_admin") as admin,
            patch.object(windows, "prepare_desktop"),
            patch.object(windows, "choose", side_effect=AssertionError("unexpected GUI")),
            patch("ok.OK") as create,
        ):
            main.main()
        admin.assert_called_once()
        tasks = create.call_args.args[0]["onetime_tasks"]
        self.assertEqual([name for _, name in tasks[:2]], ["LauncherTask", "DailyUnifiedTask"])
        create.return_value.start.assert_called_once_with()

    def test_packaged_main_binds_and_registers_without_sending_input(self):
        path = "C:/mock/bin/" + GAME_EXE
        row = (100, "SilverPalace ", GAME_EXE, path)
        target = live.Window(100, 88, 1., path, row[1], GAME_CLASS, (1920, 1080))
        app = Mock()
        qt = Mock()
        try:
            with patch.object(sys, "argv", ["main.py"]), patch.dict(os.environ, {"OK_SP_GAME_EXE": ""}), \
                 patch("pyappify.is_package_install", return_value=True), \
                 patch("pyappify.install_portable_launcher") as install, \
                 patch("PySide6.QtWidgets.QApplication", return_value=qt), patch("PySide6.QtGui.QIcon"), \
                 patch.object(windows.win32_window, "find_all_visible_windows", return_value=[row]), \
                 patch.object(windows.win32gui, "GetClassName", return_value=GAME_CLASS), \
                 patch.object(windows.win32process, "GetWindowThreadProcessId", return_value=(1, 88)), \
                 patch.object(live.Window, "identify", return_value=target), \
                 patch.object(live, "_selected", None), patch("ok.OK", return_value=app) as create:
                main.main()
                self.assertEqual(live._selected, target)
            install.assert_called_once()
            qt.shutdown.assert_called_once()
            app.start.assert_called_once()
            config = create.call_args.args[0]
            self.assertEqual(config["windows"]["capture_method"], ["WGC"])
            self.assertIn(["src.tasks.TrainingTask", "TrainingTask"], config["onetime_tasks"])
        finally:
            os.chdir(Path(__file__).resolve().parent.parent)
