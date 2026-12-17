"""仅向本次自动绑定的 Windows 客户区发送已核对的地产动作。"""
from dataclasses import dataclass
import os
from pathlib import Path
import time

import psutil
import pywintypes
import win32api
import win32gui
import win32process
import win32security
from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod
from ok.device.interaction_methods.pynput import PynputInteraction

from src.config import GAME_CLASS, GAME_EXE
from src.estate_run import BONUS, ESC, INCOME, button
from src.resolution import client_point, supported_size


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
            raise RuntimeError('目标不是可绑定的游戏窗口。')
        process = psutil.Process(pid)
        size = win32gui.GetClientRect(hwnd)[2:]
        if not size[1] or abs(size[0] / size[1] - 16/9) > .015:
            raise RuntimeError('地产自动操作需要完整的 16:9 客户区。')
        return cls(hwnd, pid, process.create_time(), process.exe(), title, win32gui.GetClassName(hwnd), size)


_selected = None
LOCK = Path('configs/estate-pending.txt')


def integrity(pid):
    """只查 Windows 令牌完整性级别。PROCESS_QUERY_LIMITED_INFORMATION 和 TOKEN_QUERY。"""
    proc = win32api.OpenProcess(0x1000, False, pid)
    try:
        token = win32security.OpenProcessToken(proc, 8)
        try:
            sid = win32security.GetTokenInformation(token, win32security.TokenIntegrityLevel)[0]
            return sid.GetSubAuthority(sid.GetSubAuthorityCount() - 1)
        finally:
            token.Close()
    finally:
        proc.Close()


def bind(hwnd, title, path, pid):
    global _selected
    _selected = None
    target = Window.identify(hwnd)
    if ((target.title, target.path, target.pid) != (title, path, pid)
            or target.cls != GAME_CLASS or target.title.strip() != 'SilverPalace'
            or Path(target.path).name.casefold() != GAME_EXE.casefold()):
        raise RuntimeError('游戏窗口身份不匹配，请重试连接。')
    _selected = target


def refresh_binding(capture):
    """只在新任务开始时跟随 OK 已重连的窗口。运行中始终使用原目标。"""
    global _selected
    from ok.util import win32_window
    from src.config import game_window
    if _selected is None:
        raise RuntimeError('游戏尚未绑定，未发送输入')
    hwnd, title, _, path = game_window(win32_window.find_all_visible_windows(), win32gui.GetClassName)
    if os.path.normcase(path) != os.path.normcase(_selected.path):
        raise RuntimeError('游戏安装路径已改变，请重新打开助手确认绑定')
    if capture.hwnd_window.hwnd != hwnd or getattr(capture, 'capture_hwnd', 0) not in (0, hwnd):
        raise RuntimeError('WGC 正在重连游戏窗口，请等画面稳定后重新启动任务')
    target = Window.identify(hwnd)
    if (target.title != title or target.cls != GAME_CLASS or target.pid <= 0
            or os.path.normcase(target.path) != os.path.normcase(path)
            or target.pid != win32process.GetWindowThreadProcessId(hwnd)[1]):
        raise RuntimeError('窗口身份已变化，未发送输入')
    _selected = target


class LiveInput(PynputInteraction):
    def __init__(self, capture, *, refresh=False):
        if _selected is None:
            raise RuntimeError('游戏未绑定，请打开客户端并重启助手。')
        if LOCK.exists():
            raise RuntimeError('上次领取结果未核实，已阻止重复操作。请先人工核账，见 README。')
        if not isinstance(capture, WindowsGraphicsCaptureMethod):
            raise RuntimeError('实机任务要求 WGC 截图，未发送输入。')
        if refresh:
            refresh_binding(capture)
        self.identity = _selected
        self.target = _selected.hwnd
        self.size = _selected.size
        if not supported_size(self.size):
            raise RuntimeError(f'暂不支持客户区 {self.size}。请使用 1280×720、1600×900、1920×1080、2560×1440 或 3840×2160，无黑边。')
        self._training_scrolled = False
        self.pending = None
        self.check_window(capture.hwnd_window)
        try:
            if integrity(self.identity.pid) > integrity(os.getpid()):
                raise RuntimeError('游戏权限高于助手，未发送输入。请退出助手后以管理员身份运行。')
        except pywintypes.error as error:
            if error.winerror == 87:
                raise RuntimeError('游戏已重启，请等窗口重新连接后再启动任务') from error
            raise
        window = capture.hwnd_window
        try:
            super().__init__(capture, window, keep_on_top=False)
            self.point = None
            if refresh:
                self._wait_initial_foreground()
            self.check()
        except BaseException:
            # 构造未成功时，调用方拿不到实例来撤销注册。
            monitors = getattr(window, 'visible_monitors', ())
            if self in monitors:
                monitors.remove(self)
            raise

    def _wait_initial_foreground(self):
        # 只有新任务的首次绑定允许请求一次前台。后续模块与执行中失焦均直接停止。
        self._check_binding()
        deadline = time.monotonic() + 1.5
        if win32gui.GetForegroundWindow() != self.target:
            try:
                win32gui.SetForegroundWindow(self.target)
            except pywintypes.error as exc:
                raise RuntimeError('Windows 未允许切到前台。请从助手窗口手动启动任务。') from exc
        since = None
        while True:
            self._check_binding()
            now = time.monotonic()
            if now >= deadline:
                raise RuntimeError('等待游戏窗口切换到前台超时，未发送输入。')
            if win32gui.GetForegroundWindow() != self.target:
                since = None
            elif since is None:
                since = now
            elif now - since >= .1:
                return
            time.sleep(min(.025, deadline-now))

    def check_window(self, window):
        if (window.hwnd != self.target or (window.top_hwnd or window.hwnd) != self.target
                or window.top_offset_x or window.top_offset_y or Window.identify(self.target) != self.identity):
            raise RuntimeError('窗口、进程或客户区发生变化，已停止输入。')

    def _check_binding(self):
        if win32api.GetAsyncKeyState(0x79) & 0x8000:  # F10
            raise RuntimeError('按下 F10，停止本次前台操作')
        self.check_window(self.hwnd_window)
        if getattr(self.capture, 'capture_hwnd', 0) not in (0, self.target):
            raise RuntimeError('WGC 截图目标已切换，停止本次前台操作')

    def check(self):
        self._check_binding()
        if win32gui.GetForegroundWindow() != self.target:
            raise RuntimeError('所选窗口不在前台，已停止输入。')

    def clickable(self):
        self.check()
        if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 4, 16, 17, 18, 27, 91, 92)):
            raise RuntimeError('检测到按键或鼠标按下，停止输入。')
        if self.point is not None:
            pos = win32gui.GetCursorPos()
            if (pos != win32gui.ClientToScreen(self.target, self.point)
                    or win32gui.WindowFromPoint(pos) != self.target):
                raise RuntimeError('光标偏移或目标被遮挡，停止点击。')
        return True

    def send(self, action, boxes):
        self.check()
        self.point = None
        if action == ESC:
            self.send_key('esc', down_time=.06)
            return
        point = button(action, boxes)
        if point is None:
            raise RuntimeError('缺少唯一的目标按钮，未点击。')
        x, y = point
        w, h = self.size
        client = round(x*w/1920), round(y*h/1080)
        pos = win32gui.ClientToScreen(self.target, client)
        if (tuple(self.capture.get_abs_cords(*client)) != pos
                or win32gui.WindowFromPoint(pos) != self.target):
            raise RuntimeError('客户区坐标不一致或按钮被遮挡，未点击。')
        self.move(*client)
        self.point = client
        time.sleep(.09)
        self.clickable()
        if action in (BONUS, INCOME):
            # 必须先取得独占记录。中断、超时、输入失败或异常退出均保留待核验状态。
            LOCK.parent.mkdir(exist_ok=True)
            with LOCK.open('x', encoding='utf8') as f:
                self.pending = action
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + action)
                f.flush()
                os.fsync(f.fileno())
        self.click(name=action, down_time=.06)

    def send_reward_esc(self, guard):
        # New modules only; old send()/confirmed() behavior unchanged.
        self.point = None
        guard()
        self.clickable()
        self.send_key('esc', down_time=.06)

    def send_reward_point(self, action, point, guard):
        # Caller has validated a same-frame target and reserved its journal entry.
        reward_areas = {
            'training_tab': (547, 200, 775, 276),
            'settings_menu': (1519, 281, 1600, 359),
            'settings_settings': (1194, 31, 1256, 96),
            'settings_classic': (1544, 510, 1715, 587),
            'settings_fold': (1544, 510, 1715, 587),
            'settings_pick_simple': (1550, 680, 1715, 737),
            'settings_simple': (1793, 15, 1896, 111),
            'roam_entry': (501, 445, 619, 515), 'roam_tab': (279, 201, 484, 277),
            'roam_claim': (1470, 342, 1601, 781), 'footprint_claim': (291, 308, 365, 722),
            'pass_entry': (1395, 392, 1535, 516),
            'pass_tasks_tab': (850, 27, 931, 103), 'pass_track_tab': (760, 25, 836, 102),
            'pass_track_claim': (1314, 950, 1498, 1025), 'pass_tasks_claim': (1314, 950, 1498, 1025),
        }
        if action in reward_areas:
            l, t, r, b = reward_areas[action]
            if not (l <= point[0] < r and t <= point[1] < b):
                raise RuntimeError('日常目标超出允许区域')
        elif action not in {'events_entry', 'sign_entry', 'calendar_entry', 'mail_entry',
                            'signin_claim', 'mail_claim', 'reward_close_overlay',
                            'calendar_claim', 'mail_all'}:
            raise RuntimeError('不支持的日常输入')
        self.click_client(action, point, guard)

    def click_client(self, action, point, guard):
        x, y = point
        if not (0 <= x < 1920 and 0 <= y < 1080):
            raise RuntimeError('目标超出客户区')
        # guard 通过 point 判断是否已悬停。不得把上次的光标位置当作本次落位。
        self.point = None
        guard()
        self.clickable()
        w, h = self.size
        client = round(x*w/1920), round(y*h/1080)
        if not (0 <= client[0] < w and 0 <= client[1] < h):
            raise RuntimeError('目标超出实际客户区')
        pos = win32gui.ClientToScreen(self.target, client)
        if (tuple(self.capture.get_abs_cords(*client)) != pos
                or win32gui.WindowFromPoint(pos) != self.target):
            raise RuntimeError('坐标不一致或遮挡')
        self.move(*client)
        self.point = client
        time.sleep(.045 if action == 'activity_hand' and y in (780, 938, 965) else .09)
        guard()
        self.clickable()
        self.click(name=action, down_time=.06)

    def training_turn(self, direction, guard):
        # 仅在战后看到目标方向时由历练调用。一次短水平移动，不点击、不抓取鼠标。
        step = {'left': -100, 'right': 100, 'left_small': -25, 'right_small': 25}.get(direction)
        if step is None or not supported_size(self.size):
            raise RuntimeError('历练视角方向或尺寸不明')
        step = round(step*self.size[0]/1920)
        guard()
        self.point = None
        self.clickable()
        pos = win32gui.GetCursorPos()
        x,y = win32gui.ScreenToClient(self.target, pos)
        if (not (0 <= x < self.size[0] and 0 <= x+step < self.size[0] and 0 <= y < self.size[1])
                or win32gui.WindowFromPoint(pos) != self.target
                or win32gui.WindowFromPoint((pos[0]+step,pos[1])) != self.target):
            raise RuntimeError('鼠标位置或目标被遮挡，未调整视角')
        # OK 的 move 会设置绝对光标位置，锁定视角的游戏需要相对位移。
        import win32con
        guard()
        self.clickable()
        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, step, 0, 0, 0)
        guard()

    def training_scroll(self, point, guard):
        """仅下翻一次潜质探索列表。调用方重新识别卡片，本操作不点选。"""
        if self._training_scrolled:
            raise RuntimeError('本次已下翻历练列表，不重复滚动')
        if (not supported_size(self.size) or not isinstance(point, tuple) or len(point) != 2
                or not all(type(n) is int for n in point)
                or not (1120 <= point[0] < 1190 and 650 <= point[1] < 690)):
            raise RuntimeError('历练滚动位置超出已确认区域')
        self._scroll_once(point, guard, training=True)

    def hotel_scroll(self, guard, ticks, still_list):
        """城中大事左栏。每格检查标题和光标，整组后由任务重读目录。"""
        if type(ticks) is not int or not 1 <= ticks <= 3 or not callable(still_list):
            raise RuntimeError('旅馆滚动范围或目录复核无效')
        return self._scroll_once((190,740), guard, ticks=ticks, still_list=still_list)

    def _scroll_once(self, point, guard, *, training=False, ticks=1, still_list=None):
        point = client_point(point, self.size)

        def check():
            guard()
            self.clickable()
            pos = win32gui.ClientToScreen(self.target, point)
            if (self.capture.hwnd_window is not self.hwnd_window
                    or tuple(self.capture.get_abs_cords(*point)) != pos
                    or win32gui.WindowFromPoint(pos) != self.target):
                raise RuntimeError('滚动窗口、坐标或遮挡状态变化')

        self.point = None
        check()
        self.move(*point)
        self.point = point
        try:
            for i in range(ticks):
                time.sleep(.045 if i else .09)
                if still_list and not still_list():
                    return i
                check()
                if training:
                    self._training_scrolled = True
                self.scroll(*point, -1)
            return ticks
        finally:
            self.point = None

    def activity_keys(self, keys, seconds, guard, release_when=None):
        if keys == ('space',):
            allowed = seconds in (.07, .95) or (seconds == 1.1 and release_when is not None)
        elif keys == ('f',):
            allowed = seconds == .06 and release_when is None
        elif keys == ('w',) and release_when is not None:
            allowed = callable(release_when) and 0 < seconds <= 2.1
        else:
            allowed = keys in (('w',), ('w', 'a'), ('w', 'd'), ('w', 'shift')) and 0 < seconds <= .12
        if not allowed:
            raise RuntimeError('不支持的操作')
        self.point = None
        guard()
        self.clickable()
        if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (32, 65, 68, 70, 87)):
            raise RuntimeError('检测到手动按键，停止活动输入')
        from src.daily_flow.activities import hold_keys
        hold_keys(self._key_controller, keys, seconds, guard, release_when)

    def confirmed(self, action):
        if self.pending != action:
            raise RuntimeError('提交与回执不匹配。')
        LOCK.unlink()
        self.pending = None
