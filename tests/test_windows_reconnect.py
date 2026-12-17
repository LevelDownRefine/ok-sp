"""以两个模拟窗口复现客户端重启，不连接真实桌面设备。"""
from dataclasses import replace
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if sys.platform == 'win32':
    try:
        from src import estate_live as live
        from src import windows
        from ok import og
    except ImportError:
        live = None
else:
    live = None


@unittest.skipIf(live is None, '需要 Windows OK 运行库')
class ReconnectTests(unittest.TestCase):
    def setUp(self):
        old = live.Window(10, 101, 1., 'C:\\Game\\'+live.GAME_EXE, 'SilverPalace  ', live.GAME_CLASS, (1920,1080))
        self.old = old
        self.current = replace(old, hwnd=20, pid=202, started=2.)
        self.win = SimpleNamespace(hwnd=20,top_hwnd=20,top_offset_x=0,top_offset_y=0)
        self.capture = SimpleNamespace(hwnd_window=self.win, capture_hwnd=20)
        self.candidates = [(20, old.title, live.GAME_EXE, old.path)]
        self.enterContext(patch.object(live,'_selected',old))
        self.enterContext(patch.object(windows.win32_window, 'find_all_visible_windows',return_value=self.candidates))
        self.enterContext(patch.object(live.win32gui, 'GetClassName',return_value=old.cls))
        self.enterContext(patch.object(live.win32process, 'GetWindowThreadProcessId',return_value=(1,202)))
        self.enterContext(patch.object(live.Window, 'identify',return_value=self.current))

    def test_reconnect_only_before_first_module(self):
        adapter = windows.地产前台键鼠(self.capture,self.win)
        with patch.object(og,'executor',SimpleNamespace(is_executor_thread=lambda: True)), \
             patch.object(live,'LiveInput') as create:
            adapter.on_run()
            adapter.estate_input()
            create.assert_called_with(self.capture,refresh=True)
            adapter.estate_input()
            create.assert_called_with(self.capture,refresh=False)
        live.refresh_binding(self.capture)
        self.assertEqual(live._selected,self.current)
        driver = SimpleNamespace(identity=self.current,target=20)
        self.win.hwnd = 30
        with self.assertRaises(RuntimeError):
            live.LiveInput.check_window(driver,self.win)

    def test_no_switch_to_other_path_multiple_clients_or_unmatched_wgc(self):
        self.capture.capture_hwnd=10
        with self.assertRaises(RuntimeError):
            live.refresh_binding(self.capture)
        self.capture.capture_hwnd=20
        self.candidates.append(self.candidates[0])
        with self.assertRaises(RuntimeError):
            live.refresh_binding(self.capture)
        self.candidates.pop()
        self.candidates[0]=(20,self.old.title,live.GAME_EXE,'D:\\New\\'+live.GAME_EXE)
        with self.assertRaises(RuntimeError):
            live.refresh_binding(self.capture)
        self.assertEqual(live._selected,self.old)
