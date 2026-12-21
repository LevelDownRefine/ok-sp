"""将窗口元数据查询限制在程序路径，不查询命令行。"""
import os
import psutil
import win32process
import win32gui
import pywintypes
from src.wgc_compat import install as install_wgc_compat

install_wgc_compat()

from ok import DoNothingInteraction
from ok.util import win32_window


def image_path(hwnd):
    try:
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        path = psutil.Process(pid).exe()
        return os.path.basename(path), path, ''
    except (psutil.Error, OSError, ValueError, pywintypes.error):
        return '', '', ''


class 只读(DoNothingInteraction):
    def __init__(self, capture, hwnd_window):
        # Windows 设备管理器额外传入窗口，原生空交互只需要截图对象。
        super().__init__(capture)


class 地产前台键鼠(只读):
    _fresh_task = False

    def on_run(self):
        # OK 在入队与执行前均调用。只允许执行线程为新任务打开一次重连机会。
        from ok import og
        if og.executor.is_executor_thread():
            self._fresh_task = True

    def _new_input(self, driver):
        initial, self._fresh_task = self._fresh_task, False
        return driver(self.capture, refresh=initial)

    def foreground_input(self):
        from src.estate_live import LiveInput
        return self._new_input(LiveInput)

    def estate_input(self):
        from src.estate_input import EstateInput
        return self._new_input(EstateInput)


def prepare_desktop():
    # 与 OK 初始化时采用相同的物理像素坐标，避免绑定后客户区尺寸变化。
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(2)


def focus_game(hwnd):
    """将游戏切到前台并确认焦点。

    对应 ok-nte@7b768a5 src/tasks/BaseNTETask.py 的 check_login
    （L853–861）。SP 在前台输入前额外检查窗口身份。

    Args:
        hwnd: 已绑定的游戏窗口句柄。

    Raises:
        RuntimeError: 游戏窗口未保持前台。
    """
    import ctypes
    from contextlib import ExitStack

    import win32con
    import time

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    foreground = win32gui.GetForegroundWindow()
    if foreground == hwnd:
        return
    current = ctypes.windll.kernel32.GetCurrentThreadId()
    attach = ctypes.windll.user32.AttachThreadInput
    targets = {win32process.GetWindowThreadProcessId(window)[0]
               for window in (hwnd, foreground) if window}
    with ExitStack() as cleanup:
        for thread in targets - {current}:
            if attach(current, thread, True):
                cleanup.callback(attach, current, thread, False)
        try:
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except pywintypes.error:
            if win32gui.GetForegroundWindow() != hwnd:
                raise
    time.sleep(.1)
    if win32gui.GetForegroundWindow() != hwnd:
        raise RuntimeError('游戏未保持前台，已停止输入')


def configure(config):
    if config.get('child_session'):
        from src.child_session_runtime import install as install_child_session
        install_child_session()
        config['windows']['interaction'] = [只读]
        config['windows']['capture_method'] = ['ChildSession']
    win32_window.get_exe_by_hwnd = image_path
    config['windows'].setdefault('interaction', [只读])


def connect_child_session():
    """Build the opt-in configuration without touching any host game window."""
    from src.config import build_config, child_session_config, GAME_CLASS, GAME_EXE
    config = build_config(GAME_EXE, GAME_CLASS, 'SilverPalace', child_session=child_session_config())
    config['windows']['start_exe'] = True
    config['windows']['capture_method'] = ['ChildSession']
    config['windows']['interaction'] = [只读]
    return config


def game_config(title=''):
    """构造普通桌面游戏配置。

    参考 ok-nte@7b768a5 src/config.py 的 windows（L119–148）。
    SP 使用 WGC 截图和受保护的前台输入。

    Args:
        title: 窗口原始标题，冷启动尚未发现窗口时留空。

    Returns:
        dict: 供 OK 初始化或选择截图方式的配置。
    """
    from src.config import build_config, GAME_CLASS, GAME_EXE
    config = build_config(GAME_EXE, GAME_CLASS, title)
    config['windows'].update(capture_method=['WGC'], interaction=[地产前台键鼠])
    return config


def bind_game(window):
    """绑定白银之城的输入目标。

    这是 SP 在上游 LauncherTask._capture_game（ok-nte@7b768a5
    src/tasks/onetime/LauncherTask.py L161–166）前增加的身份核验。

    Args:
        window: 包含句柄、标题、进程名和路径的窗口记录。

    Returns:
        str: 经核验的窗口标题。
    """
    from src.estate_live import bind
    hwnd, title, _, path = window
    bind(hwnd, title, path, win32process.GetWindowThreadProcessId(hwnd)[1])
    return title


def connect_game(*, diagnostics=False):
    from src.config import build_config, game_window, GAME_CLASS
    window = game_window(win32_window.find_all_visible_windows(), win32gui.GetClassName)
    if diagnostics:
        _, title, exe, _ = window
        return build_config(exe, GAME_CLASS, title, diagnostics=True)
    return game_config(bind_game(window))


def choose(tools=False):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    app = QApplication([])
    app.setWindowIcon(QIcon('assets/ok-sp.ico'))
    errors = (ValueError, RuntimeError, OSError, psutil.Error, pywintypes.error)
    message = '离线工具和独立测试窗口不会操作游戏。'
    if not tools:
        try:
            config = connect_game()
        except errors as exc:
            message = str(exc)
        else:
            app.shutdown()
            return config

    dialog = QDialog()
    dialog.setWindowTitle('ok-sp助手 · 本地工具' if tools else 'ok-sp助手 · 等待游戏窗口')
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    status = QLabel(message)
    status.setMinimumWidth(440)
    status.setWordWrap(True)
    layout.addWidget(status)
    row = QHBoxLayout()
    layout.addLayout(row)
    result = None

    def run(factory):
        nonlocal result
        try:
            result = factory()
        except errors as exc:
            status.setText(str(exc))
            return
        dialog.accept()

    def show_offline():
        from src.offline import OfflineDialog
        viewer = OfflineDialog(dialog)
        viewer.exec()
        viewer.deleteLater()

    after_check = []

    def show_check():
        # 只读自检；模态期间等待窗口暂停轮询连接（见 poll），关闭后重新计算等待时限。
        from src.connection_check import show_dialog
        check = show_dialog(dialog)
        check.exec()
        check.deleteLater()
        for hook in after_check:
            hook()

    from src.estate_local import launch
    check = QPushButton('连接自检（只读）')
    check.setAutoDefault(False)
    check.clicked.connect(show_check)
    row.addWidget(check)
    if tools:
        diagnostics = QPushButton('窗口诊断（只读）')
        diagnostics.clicked.connect(lambda: run(lambda: connect_game(diagnostics=True)))
        row.addWidget(diagnostics)
    for label, action in [('离线截图…', show_offline), ('自动地产 · 独立窗口', lambda: run(launch))]:
        button = QPushButton(label)
        button.clicked.connect(action)
        row.addWidget(button)
    if not tools:
        from PySide6.QtCore import QElapsedTimer, QLockFile, QStandardPaths, QTimer, QUrl
        from PySide6.QtGui import QDesktopServices
        from pathlib import Path
        from src.game_start import request_start

        start = QPushButton('启动游戏（TapTap）')
        start.setAutoDefault(False)
        row.addWidget(start)
        timer = QTimer(dialog)
        elapsed = QElapsedTimer()
        lock = QLockFile(str(Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.TempLocation)) / 'ok-sp-taptap-754910.lock'))
        lock.setStaleLockTime(0)

        def poll():
            if app.activeModalWidget() not in (dialog, None):
                return
            if elapsed.elapsed() >= 120000:
                timer.stop()
                status.setText('等待游戏窗口超时，未重复启动。请先完成登录或更新，再点「重试连接」。')
                return
            try:
                config = connect_game()
            except errors:
                return
            timer.stop()
            run(lambda: config)

        def start_game():
            if not start.isEnabled():
                return
            start.setEnabled(False)
            try:
                if not lock.tryLock(0):
                    raise RuntimeError('已有助手正在等待游戏或无法取得启动锁，请手动连接。')
                message = request_start(
                    QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation),
                    psutil.process_iter(['name']),
                    lambda url: QDesktopServices.openUrl(QUrl(url)))
            except errors as exc:
                status.setText(str(exc))
                return
            status.setText(message + '正在等待窗口。登录、验证码和更新请手动完成。')
            elapsed.start()
            timer.start(1500)

        timer.timeout.connect(poll)
        after_check.append(lambda: elapsed.restart() if timer.isActive() else None)
        start.clicked.connect(start_game)

        def finish_wait():
            timer.stop()
            if lock.isLocked():
                lock.unlock()

        dialog.finished.connect(finish_wait)
        retry = QPushButton('重试连接')
        retry.clicked.connect(lambda: run(connect_game))
        retry.setDefault(True)
        row.addWidget(retry)
    dialog.exec()
    app.shutdown()
    return result


def ensure_task_admin(script):
    """请求管理员权限并将子进程退出码传回调度器。

    对应 ok-nte@7b768a5 src/tasks/onetime/LauncherTask.py 的
    _check_admin（L772–781）。SP 在创建应用前提权以保留 CLI 等待语义。

    Args:
        script: 源码入口或打包程序的绝对路径。

    Raises:
        SystemExit: 非管理员进程等待提权进程完成后退出。
    """
    import ctypes
    import subprocess
    import sys

    if ctypes.windll.shell32.IsUserAnAdmin():
        return
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    args = sys.argv[1:] if getattr(sys, 'frozen', False) else [str(script), *sys.argv[1:]]
    result = shell.ShellExecuteEx(
        fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
        lpVerb='runas',
        lpFile=sys.executable,
        lpParameters=subprocess.list2cmdline(args),
        lpDirectory=str(script.parent),
        nShow=1,
    )
    assert 'hProcess' in result
    process = result['hProcess']
    try:
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        raise SystemExit(win32process.GetExitCodeProcess(process))
    finally:
        process.Close()
