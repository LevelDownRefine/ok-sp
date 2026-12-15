"""将窗口元数据查询限制在程序路径，不查询命令行。"""
import os
import psutil
import win32process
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


def configure(config):
    win32_window.get_exe_by_hwnd = image_path
    config['windows']['interaction'] = [只读]


def choose():
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout,
                                   QLabel, QPushButton, QVBoxLayout)
    from src.config import build_config
    app = QApplication([])
    dialog = QDialog()
    dialog.setWindowTitle('ok-sp · 绑定窗口')
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(14)
    layout.addWidget(QLabel('请选择已打开、允许截图的窗口，或直接输入实际进程文件名（含 .exe）。'))
    targets = QComboBox()
    targets.setEditable(True)
    targets.setMinimumWidth(510)
    targets.setMaximumWidth(650)
    targets.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    targets.lineEdit().setPlaceholderText('选择目标窗口或填写进程名')
    layout.addWidget(targets)
    risk = QLabel('自动输入可能导致收益回收、封号。仅限运营方明确允许的环境。\n运行时会切换到游戏前台，请勿操作键鼠或遮挡游戏。')
    risk.setWordWrap(True)
    risk.setStyleSheet('color: #bd5321; font-weight: bold')
    layout.addWidget(risk)
    consent = QCheckBox('我已获准对所选窗口自动领取地产奖励（仅本次绑定，仍需手动启动任务）')
    consent.setObjectName('estatePermission')
    consent.setEnabled(False)
    layout.addWidget(consent)
    def selected():
        i = targets.currentIndex()
        if i >= 0 and targets.itemText(i) == targets.currentText():
            return targets.itemData(i)

    def changed(*_):
        consent.setChecked(False)
        consent.setEnabled(bool(selected()))

    targets.currentIndexChanged.connect(changed)
    targets.editTextChanged.connect(changed)
    status = QLabel('按标题与进程名绑定。若标题经常变化，可只输入进程名。')
    status.setWordWrap(True)
    layout.addWidget(status)
    credit = QLabel('基于 <a href="https://github.com/ok-oldking/ok-script">ok-script</a> · 非官方测试版')
    credit.setOpenExternalLinks(True)
    row = QHBoxLayout()
    layout.addLayout(row)
    row.addWidget(credit)
    row.addStretch()
    offline = QPushButton('离线截图…')
    def show_offline():
        from src.offline import OfflineDialog
        viewer = OfflineDialog(dialog)
        viewer.exec()
        viewer.deleteLater()
    offline.clicked.connect(show_offline)
    row.addWidget(offline)
    refresh = QPushButton('刷新')
    start = QPushButton('进入助手')
    start.setDefault(True)
    row.addWidget(refresh)
    row.addWidget(start)
    result = None

    def local_test():
        nonlocal result
        from src.estate_local import launch
        try:
            result = launch()
        except (ValueError, OSError) as exc:
            status.setText(str(exc))
            return
        dialog.accept()

    estate = QPushButton('自动地产 · 独立窗口')
    estate.clicked.connect(local_test)
    row.insertWidget(0, estate)

    def reload_windows():
        targets.clear()
        for hwnd, title, exe, path in win32_window.find_all_visible_windows():
            if exe and hwnd != int(dialog.winId()):
                try:
                    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                except pywintypes.error:
                    continue
                targets.addItem(f'{title.strip()}  ·  {exe}  ·  {pid}', (exe, title, hwnd, path, pid))
        targets.setCurrentIndex(-1)

    def accept():
        nonlocal result
        text = targets.currentText().strip()
        entry = selected()
        exe, title = entry[:2] if entry else (text, '')
        try:
            config = build_config(exe, title=title)
            if consent.isChecked() and entry:
                from src.estate_live import bind
                bind(entry[2], title, entry[3], entry[4])
                config['windows']['capture_method'] = ['WGC']
                config['gui_title'] += ' · 地产输入已启用'
            result = config
        except (ValueError, RuntimeError, OSError, psutil.Error, pywintypes.error) as error:
            status.setText(str(error))
            return
        dialog.accept()

    refresh.clicked.connect(reload_windows)
    start.clicked.connect(accept)
    reload_windows()
    dialog.exec()
    # OK 自己创建 QApplication，先释放选择器的实例。
    app.shutdown()
    return result
