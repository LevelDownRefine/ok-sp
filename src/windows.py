"""将窗口元数据查询限制在程序路径，不查询命令行。"""
import os
import psutil
import win32process
import win32gui
import pywintypes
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
    # 其他任务继续使用空交互。仅自动地产任务开始时创建有窗口校验的输入实例。
    def estate_input(self):
        from src.estate_live import LiveInput
        return LiveInput(self.capture)


def configure(config):
    win32_window.get_exe_by_hwnd = image_path
    config['windows'].setdefault('interaction', [只读])


def connect_game():
    from src.config import build_config, game_window, GAME_CLASS
    from src.estate_live import bind
    hwnd, title, exe, path = game_window(win32_window.find_all_visible_windows(), win32gui.GetClassName)
    bind(hwnd, title, path, win32process.GetWindowThreadProcessId(hwnd)[1])
    config = build_config(exe, GAME_CLASS, title)
    config['windows'].update(capture_method=['WGC'], interaction=[地产前台键鼠])
    config['gui_title'] += ' · 地产前台键鼠 · 仅限授权使用，有封号风险'
    return config


def choose(tools=False):
    from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    app = QApplication([])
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
    dialog.setWindowTitle('ok-sp · 本地工具' if tools else 'ok-sp · 等待游戏窗口')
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

    from src.estate_local import launch
    for label, action in [('离线截图…', show_offline), ('自动地产 · 独立窗口', lambda: run(launch))]:
        button = QPushButton(label)
        button.clicked.connect(action)
        row.addWidget(button)
    if not tools:
        retry = QPushButton('重试连接')
        retry.clicked.connect(lambda: run(connect_game))
        retry.setDefault(True)
        row.addWidget(retry)
    dialog.exec()
    app.shutdown()
    return result
