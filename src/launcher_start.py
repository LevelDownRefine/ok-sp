"""Startup via the official launcher, adapted from ok-nte's LauncherTask.

Flow:
  1. If the game is already running, bind capture to the game window.
  2. Otherwise find/start the official launcher (Launcher.exe / SilverPalaceLauncherCN.exe).
  3. Bind capture to the launcher window and locate the "Start Game" button by its
     distinctive beige color (no OCR, no templates).
  4. Click with the real mouse, wait for the game process/window, then rebind capture.

Note: launching the bare client exe is not supported -- it exits without the
short-lived key issued by the launcher.
"""
import os
import re

LAUNCHER_EXES = ['SilverPalaceLauncherCN.exe', 'Launcher.exe']
LAUNCHER_TITLE = '白银之城'

# "Start Game" button recognition: beige/gold, largest connected component at bottom-right.
# Measured button median (R,G,B) = (242,227,184); its area is ~4x any other beige region.
START_BTN_COLOR = {'r': (235, 255), 'g': (215, 250), 'b': (170, 220)}
START_BTN_ROI = (0.6, 0.7)  # bottom-right only, avoid beige pixels in the artwork
MIN_BTN_AREA = 300
START_BTN_RB_DIFF = (30, 80)  # R-B channel difference range


def exe_names(exes=LAUNCHER_EXES):
    return {str(n).lower() for n in exes}


def _is_launcher_exe(path):
    """路径 basename 是否为启动器 exe 且实际存在。"""
    return bool(path) and os.path.basename(path).lower() in {n.lower() for n in LAUNCHER_EXES} and os.path.exists(path)


def launcher_exe_path(configured=''):
    """解析启动器路径：优先用已配置路径，其次注册表卸载项。

    与 ok-nte 一致，不硬编码任何安装目录；解析不到返回空字符串，
    由调用方提示用户手工配置。
    """
    if _is_launcher_exe(configured):
        return configured
    candidates = []
    try:
        import winreg
        roots = [(winreg.HKEY_LOCAL_MACHINE, 0),
                 (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                 (winreg.HKEY_CURRENT_USER, 0)]
        sub = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
        for root, view in roots:
            try:
                with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | view) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sk:
                                vals = {}
                                for name in ('DisplayName', 'InstallLocation', 'DisplayIcon', 'UninstallString'):
                                    try:
                                        vals[name] = str(winreg.QueryValueEx(sk, name)[0])
                                    except OSError:
                                        vals[name] = ''
                                combined = ' '.join(vals.values()).lower()
                                if not any(t in combined for t in ('silverpalace', '白银之城', 'silver palace')):
                                    continue
                                for value in vals.values():
                                    for exe in LAUNCHER_EXES:
                                        m = re.search(rf'"?([a-zA-Z]:\\[^"]*?{re.escape(exe)})"?', value, re.I)
                                        if m:
                                            candidates.append(m.group(1))
                                if vals['InstallLocation']:
                                    base = vals['InstallLocation'].strip().strip('"')
                                    candidates.append(os.path.join(base, 'Launcher.exe'))
                                    candidates.append(os.path.join(os.path.dirname(base), 'Launcher.exe'))
                        except OSError:
                            continue
            except OSError:
                pass
    except ImportError:
        pass
    for path in candidates:
        if _is_launcher_exe(path):
            return path
    return ''
def click_start_button(task, box):
    """用真实鼠标点击启动器按钮。Qt 启动器不响应 PostMessage 合成鼠标消息。"""
    import time
    import win32api
    import win32con
    import win32gui
    hit = find_launcher_window(task)
    hwnd = hit[0][0] if hit else 0
    if hwnd:
        try:
            if win32gui.IsIconic(hwnd):
                ensure_window_visible(hwnd, task)
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.3)
        except Exception as e:
            if task:
                task.log_warning(f'激活启动器窗口失败: {e}')
    cx = int(getattr(box, 'x', 0)) + int(getattr(box, 'width', 0)) // 2
    cy = int(getattr(box, 'y', 0)) + int(getattr(box, 'height', 0)) // 2
    if hwnd:
        try:
            cx, cy = win32gui.ClientToScreen(hwnd, (cx, cy))
        except Exception:
            pass
    if task:
        task.log_info(f'真实鼠标点击「开始游戏」屏幕坐标 ({cx},{cy})')
    win32api.SetCursorPos((cx, cy))
    time.sleep(0.1)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.08)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(2)

def ensure_window_visible(hwnd, task=None):
    """恢复最小化/隐藏的窗口。返回是否可见且未最小化。

    ShowWindow(SW_RESTORE) 在部分远程/子会话不生效，
    额外用 PostMessage(WM_SYSCOMMAND, SC_RESTORE) 兜底（实测有效）。
    """
    if not hwnd:
        return False
    import win32gui
    import win32con
    import time
    if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd):
        return True
    if task:
        task.log_info(f'窗口 {hwnd} 处于最小化/隐藏，尝试恢复')
    win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_RESTORE, 0)
    time.sleep(0.6)
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    time.sleep(0.4)
    ok = win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd)
    if task:
        task.log_info(f'窗口恢复结果: {ok}, rect={win32gui.GetWindowRect(hwnd)}')
    return ok



def find_launcher_window(task=None):
    """找到启动器进程的主窗口句柄（带标题、尺寸可用）。"""
    import psutil
    import win32gui
    import win32process
    wanted = {n.lower() for n in LAUNCHER_EXES}
    hits = []
    for proc in psutil.process_iter(['pid', 'name']):
        try:
            if (proc.info.get('name') or '').lower() not in wanted:
                continue
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        pid = proc.info['pid']
        found = []
        def cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, wp = win32process.GetWindowThreadProcessId(hwnd)
            if wp == pid and win32gui.GetWindowText(hwnd).strip():
                found.append(hwnd)
            return True
        win32gui.EnumWindows(cb, None)
        for hwnd in found:
            l, t, r, b = win32gui.GetWindowRect(hwnd)
            if r - l > 300 and b - t > 200:
                hits.append((hwnd, (r - l, b - t)))
    return hits


def find_start_button_by_color(frame):
    """在窗口右下区域找最大的米黄色连通块，返回 (cx, cy, area, confidence) 或 None。

    不依赖 OCR 和固定坐标；实测在 0.66x / 1.0x / 1.25x 缩放下中心均稳定在 (0.84, 0.80)。
    """
    import cv2
    import numpy as np
    h, w = frame.shape[:2]
    if frame.ndim == 2:
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    if frame.shape[2] == 4:
        frame = frame[:, :, :3]
    ox, oy = int(w * START_BTN_ROI[0]), int(h * START_BTN_ROI[1])
    b = frame[oy:h, ox:w, 0].astype(int)
    g = frame[oy:h, ox:w, 1].astype(int)
    r = frame[oy:h, ox:w, 2].astype(int)  # cv2 读进来是 BGR
    cr, cg, cb = START_BTN_COLOR["r"], START_BTN_COLOR["g"], START_BTN_COLOR["b"]
    mask = ((r >= cr[0]) & (r <= cr[1]) & (g >= cg[0]) & (g <= cg[1]) &
            (b >= cb[0]) & (b <= cb[1]) & ((r - b) >= START_BTN_RB_DIFF[0]) & ((r - b) <= START_BTN_RB_DIFF[1]))
    mask = mask.astype(np.uint8) * 255
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    best = None
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < MIN_BTN_AREA:
            continue
        x = int(stats[i, 0]) + ox
        y = int(stats[i, 1]) + oy
        bw = int(stats[i, 2])
        bh = int(stats[i, 3])
        if best is None or area > best[2]:
            best = (x + bw / 2, y + bh / 2, area, (x, y, bw, bh))
    if best is None:
        return None
    cx, cy, area, box = best
    # 置信度：面积占全图比例，按钮约 0.6%；给个归一化的分数
    confidence = min(1.0, area / (w * h) / 0.004)
    return cx, cy, area, confidence, box
