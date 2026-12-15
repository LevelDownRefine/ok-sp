"""开发用 Windows 自测，只向本进程刚创建的隐藏窗口发送固定测试事件。"""
import os
from types import SimpleNamespace

import win32api
import win32con as wc
import win32gui as gui
import win32process
from ok.device.interaction_methods.post_message import PostMessageInteraction


def main():
    events = []
    expected = [(wc.WM_KEYDOWN, ord('A')), (wc.WM_KEYUP, ord('A')),
                (wc.WM_LBUTTONDOWN, (48, 32)), (wc.WM_LBUTTONUP, (48, 32))]

    def receive(hwnd, msg, wp, lp):
        if msg in (wc.WM_KEYDOWN, wc.WM_KEYUP):
            events.append((msg, wp))
            return 0
        if msg in (wc.WM_LBUTTONDOWN, wc.WM_LBUTTONUP):
            events.append((msg, (lp & 65535, lp >> 16)))
            return 0
        return gui.DefWindowProc(hwnd, msg, wp, lp)

    cls = gui.WNDCLASS()
    cls.hInstance = win32api.GetModuleHandle(None)
    cls.lpszClassName = 'OkSpLocalTest' + str(os.getpid())
    cls.lpfnWndProc = receive
    atom = gui.RegisterClass(cls)
    hwnd = gui.CreateWindow(atom, 'ok-sp 本地回执测试', wc.WS_POPUP, 0, 0, 200, 120,
                            0, 0, cls.hInstance, None)
    try:
        if not hwnd or win32process.GetWindowThreadProcessId(hwnd)[1] != os.getpid():
            raise RuntimeError('窗口归属不符')
        window = SimpleNamespace(hwnd=hwnd, top_hwnd=hwnd, visible_monitors=[], hwnds=[],
                                 get_top_window_cords=lambda x, y: (x, y))
        backend = PostMessageInteraction(None, window)
        backend.send_key('a')
        backend.click(48, 32)
        gui.PumpWaitingMessages()
        if events != expected:
            raise RuntimeError(f'事件顺序或坐标不符 {events}')
        print('本进程隐藏窗口回执通过', events)
    finally:
        gui.DestroyWindow(hwnd)
        gui.UnregisterClass(cls.lpszClassName, cls.hInstance)


if __name__ == '__main__':
    main()
