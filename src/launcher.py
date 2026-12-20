"""普通桌面的命令行任务在 OK 初始化前连接游戏。"""

import os
import subprocess
import time
from pathlib import Path

from src.child_session_agent import LAUNCHER_EXES, _launcher_control
from src.config import GAME_EXE, game_window


def launcher_path():
    import winreg

    override = os.environ.get("OK_SP_LAUNCHER_PATH", "").strip()
    if override:
        path = Path(override)
        if (
            path.is_absolute()
            and path.name.casefold() in LAUNCHER_EXES
            and path.is_file()
        ):
            return path
        raise RuntimeError("OK_SP_LAUNCHER_PATH 必须指向官方启动器的完整路径")

    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    paths = set()
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                key = winreg.OpenKey(root, uninstall, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key, winreg.EnumKey(key, index)) as entry:
                        try:
                            name = winreg.QueryValueEx(entry, "DisplayName")[0]
                            folder = winreg.QueryValueEx(entry, "InstallLocation")[0]
                        except FileNotFoundError:
                            continue
                        if not any(
                            tag in name.lower()
                            for tag in ("白银之城", "silverpalace", "silver palace")
                        ):
                            continue
                        base = Path(folder.strip('"'))
                        if base.is_absolute():
                            for exe in ("SilverPalaceLauncherCN.exe", "Launcher.exe"):
                                if (base / exe).is_file():
                                    paths.add(base / exe)
                                    break
    if len(paths) != 1:
        raise RuntimeError("无法确定唯一启动器，请设置 OK_SP_LAUNCHER_PATH")
    return paths.pop()


def game_running():
    import psutil

    return any(
        (p.info["name"] or "").casefold() == GAME_EXE.casefold()
        for p in psutil.process_iter(["name"])
    )


def restore(hwnd):
    import win32con
    import win32gui

    if win32gui.IsIconic(hwnd):
        win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_RESTORE, 0)
        return True
    return False


def start_game():
    opened = False
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if game_running():
            return
        info = _launcher_control()
        if info.get("ambiguous", False) or "launcher_found" not in info:
            raise RuntimeError(info.get("reason", "无法确认启动器窗口"))
        if not info["launcher_found"]:
            if not opened and not game_running():
                path = launcher_path()
                subprocess.Popen([str(path)], cwd=path.parent)
                opened = True
        else:
            opened = True
            if (
                "hwnd" in info
                and not restore(info["hwnd"])
                and info.get("startable", False)
            ):
                if game_running():
                    return
                result = _launcher_control(invoke=True)
                if not result.get("invoked", False):
                    raise RuntimeError(result.get("reason", "启动器点击失败"))
                return
        time.sleep(1)
    raise RuntimeError("启动器未就绪，请检查登录或更新进度")


def game_geometry():
    from src.windows import win32_window, win32gui

    window = game_window(
        win32_window.find_all_visible_windows(),
        win32gui.GetClassName,
        allow_missing=True,
    )
    if window and not restore(window[0]):
        _, _, width, height = win32gui.GetClientRect(window[0])
        if min(width, height) > 200:
            return window[0], width, height
    return None


def connect_task():
    from src.windows import connect_game, prepare_desktop

    prepare_desktop()

    running = game_running()
    if not running:
        start_game()
    deadline = time.monotonic() + (120 if running else 600)
    stable_since = None
    previous = None
    while time.monotonic() < deadline:
        current = game_geometry()
        if current != previous:
            previous = current
            stable_since = time.monotonic()
        if current and (running or time.monotonic() - stable_since >= 8):
            config = connect_game()
            install_task_entry()
            return config
        time.sleep(1)
    raise RuntimeError("等待白银之城窗口超时，未重复点击启动器")


def enter_game(interaction, task):
    from src.child_session_runtime import (
        TITLE_ENTRY_CENTER,
        TITLE_LOAD_TIMEOUT,
        _task_start_page,
        _title_entry_snapshot,
    )

    from src.daily_flow.window_retry import WindowTemporarilyBlocked

    driver = interaction.foreground_input()
    try:
        deadline = time.monotonic() + TITLE_LOAD_TIMEOUT
        previous = None
        attempts = 0
        retry_at = 0
        paused = False

        def guard():
            driver.check()
            if not _title_entry_snapshot(task.next_frame(), task):
                raise RuntimeError("登录画面已变化，取消点击")

        while time.monotonic() < deadline:
            try:
                driver.check()
            except WindowTemporarilyBlocked:
                if not paused:
                    task.log_info("登录期间暂时失焦，等待原游戏窗口恢复")
                paused = True
                previous = None
                task.sleep(1)
                continue
            if paused:
                paused = False
                task.sleep(3)
                continue
            frame = task.next_frame()
            page = _task_start_page(frame, task) if frame is not None else None
            if page and page == previous:
                driver.check()
                task.log_info(f"已确认游戏页面 {page}")
                return
            previous = page
            if (
                not page
                and attempts < 2
                and time.monotonic() >= retry_at
                and _title_entry_snapshot(frame, task)
            ):
                task.log_info("识别到标题页，等待 3 秒复核")
                task.sleep(3)
                driver.check()
                if not _title_entry_snapshot(task.next_frame(), task):
                    continue
                driver.click_client("title_entry", TITLE_ENTRY_CENTER, guard)
                attempts += 1
                retry_at = time.monotonic() + 10
                task.log_info(f"已发送第 {attempts} 次进入点击，等待大世界或主菜单")
            task.sleep(1)
        raise RuntimeError("未确认大世界或主菜单，请检查登录或加载状态")
    finally:
        monitors = driver.hwnd_window.visible_monitors
        if driver in monitors:
            monitors.remove(driver)


def install_task_entry():
    from ok.task.TaskExecutor import TaskExecutor
    from src.child_session_runtime import _task_needs_title_entry
    from src.windows import focus_game

    original = TaskExecutor._prepare_task_for_run

    def prepare(executor, is_trigger_task):
        task = executor.current_task
        if is_trigger_task or not _task_needs_title_entry(task):
            return original(executor, is_trigger_task)
        # 仅为本次命令行启动接管首个游戏任务，后续手动任务沿用 OK 原流程。
        TaskExecutor._prepare_task_for_run = original
        wait_for_capture(executor)
        original(executor, is_trigger_task)
        interaction = executor.interaction
        hwnd = interaction.capture.hwnd_window.hwnd
        task.log_info(f"游戏截图已连接，切换前台 hwnd={hwnd}")
        focus_game(hwnd)
        enter_game(interaction, task)

    TaskExecutor._prepare_task_for_run = prepare


def wait_for_capture(executor):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        executor.check_enabled()
        if executor.interaction is not None and executor.connected():
            return
        time.sleep(0.1)
    raise RuntimeError("等待游戏截图连接超时，未发送输入")
