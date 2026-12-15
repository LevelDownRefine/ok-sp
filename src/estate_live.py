"""仅向本次在选窗页明确绑定的 Windows 客户区发送已核对的地产动作。"""
from dataclasses import dataclass
import os
from pathlib import Path
import time

import psutil
import win32gui
import win32process
from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
from ok.device.interaction_methods.post_message import PostMessageInteraction

from src.estate_run import BONUS, ESC, INCOME, button


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    started: float
    path: str
    title: str
    cls: str
    size: tuple

    @classmethod
    def identify(cls, hwnd):
        if not hwnd or not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            raise RuntimeError('所选窗口已关闭、隐藏或最小化。')
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        title = win32gui.GetWindowText(hwnd)
        if pid == os.getpid() or not title or title.startswith('ok-sp 独立地产验收 '):
            raise RuntimeError('请在窗口列表中选择获授权的游戏客户端。')
        process = psutil.Process(pid)
        size = win32gui.GetClientRect(hwnd)[2:]
        if not size[1] or abs(size[0] / size[1] - 16/9) > .015:
            raise RuntimeError('地产自动操作需要完整的 16:9 客户区。')
        return cls(hwnd, pid, process.create_time(), process.exe(), title, win32gui.GetClassName(hwnd), size)


_selected = None
LOCK = Path('configs/estate-pending.txt')


def bind(hwnd, title, path, pid):
    global _selected
    _selected = None
    target = Window.identify(hwnd)
    if (target.title, target.path, target.pid) != (title, path, pid):
        raise RuntimeError('窗口列表已发生变化，请刷新并重新选择。')
    _selected = target


class LiveInput(PostMessageInteraction):
    def __init__(self, capture):
        if _selected is None:
            raise RuntimeError('实机输入未启用。请在选窗页选择获授权的客户端并确认授权范围。')
        if LOCK.exists():
            raise RuntimeError('上次领取结果未核实，已阻止重复操作。请先人工核账，见 README。')
        if not isinstance(capture, WindowsGraphicsCaptureMethod):
            raise RuntimeError('实机任务要求 WGC 截图，未发送输入。')
        self.identity = _selected
        self.target = _selected.hwnd
        self.size = _selected.size
        self.pending = None
        self.check_window(capture.hwnd_window)
        super().__init__(capture, capture.hwnd_window)

    def check_window(self, window):
        if (window.hwnd != self.target or (window.top_hwnd or window.hwnd) != self.target
                or window.top_offset_x or window.top_offset_y or Window.identify(self.target) != self.identity):
            raise RuntimeError('窗口、进程或客户区发生变化，已停止输入。')

    def check(self):
        self.check_window(self.hwnd_window)

    def post(self, message, wParam=0, lParam=0, hwnd=None):
        self.check()
        if (hwnd or self.hwnd) != self.target:
            raise RuntimeError('实际输入目标与绑定窗口不同。')
        super().post(message, wParam, lParam, self.target)

    def send(self, action, boxes):
        self.check()
        if action == ESC:
            self.send_key('esc')
            return
        point = button(action, boxes)
        if point is None:
            raise RuntimeError('缺少唯一的目标按钮，未点击。')
        x, y = point
        w, h = self.size
        if action in (BONUS, INCOME):
            # 必须先取得独占记录。中断、超时、输入失败或异常退出均保留待核验状态。
            LOCK.parent.mkdir(exist_ok=True)
            with LOCK.open('x', encoding='utf8') as f:
                self.pending = action
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + action)
                f.flush()
                os.fsync(f.fileno())
        self.click(round(x*w/1920), round(y*h/1080), move=False, name=action)

    def confirmed(self, action):
        if self.pending != action:
            raise RuntimeError('提交与回执不匹配。')
        LOCK.unlink()
        self.pending = None
