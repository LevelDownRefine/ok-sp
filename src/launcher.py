"""普通桌面启动器查找、窗口连接与登录。

除另有说明外，上游行号均指 BnanZ0/ok-nte@7b768a5 的 LauncherTask。
https://github.com/BnanZ0/ok-nte/blob/7b768a5/src/tasks/onetime/LauncherTask.py
"""

import json
import logging
import os
import subprocess
import time
from pathlib import Path

from src.child_session_agent import LAUNCHER_EXES, _launcher_control
from src.config import GAME_EXE, game_window


LOG = logging.getLogger(__name__)
# 来自本机通过 Authenticode 验证的 SilverPalace Launcher.exe。
OFFICIAL_SIGNERS = {"F995197F1C229ECB7C19EB75D1C1B9093633A61F"}
LAUNCHER_PRODUCT = "SilverPalace Launcher"
CACHE = Path("configs/official_launcher.txt")
UNINSTALL_KEY = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\SilverPalaceLauncherCN"
)


def _registered_paths():
    """枚举官方启动器的注册表路径。

    参考上游 _find_launcher_path_from_registry（L662–729），仅查 SP 卸载项。

    Yields:
        Path: 尚未校验签名的候选路径，安装目录优先于图标路径。
    """
    import winreg

    folders, icons = [], []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(
                    root, UNINSTALL_KEY, 0, winreg.KEY_READ | view
                ) as key:
                    for name, bucket in (
                        ("InstallLocation", folders),
                        ("DisplayIcon", icons),
                    ):
                        try:
                            value, kind = winreg.QueryValueEx(key, name)
                        except FileNotFoundError:
                            continue
                        if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                            bucket.append(os.path.expandvars(value.strip()))
            except FileNotFoundError:
                continue
            except OSError as exc:
                LOG.warning("读取启动器注册表失败 %s", exc)
    for folder in folders:
        for exe in ("Launcher.exe", "SilverPalaceLauncherCN.exe"):
            yield Path(folder.strip('"')) / exe
    for icon in icons:
        path, comma, index = icon.rpartition(",")
        if comma and index.strip().lstrip("-").isdigit():
            icon = path.rstrip()
        yield Path(icon.strip('"'))


def _valid_path(path):
    """检查候选路径，参考上游 _is_launcher_exe_path（L761–764）。

    Args:
        path: 候选启动器路径。

    Returns:
        bool: 路径是否为指向已知启动器文件的绝对路径。
    """
    return (
        path.is_absolute() and path.name.casefold() in LAUNCHER_EXES and path.is_file()
    )


def verify_launcher(path: Path) -> None:
    """校验启动器签名、签名证书指纹和产品名。

    参考 AliceJump/ok-end-field 的 verify_launcher，仅信任白银之城的证书。
    https://github.com/AliceJump/ok-end-field/blob/cab6e2983e24ff3a1cc085d0037d48a7bf0b7579/src/core/official_launcher.py#L106-L143

    Args:
        path: 待执行的启动器绝对路径。

    Raises:
        RuntimeError: 无法取得签名信息、签名无效或产品身份不匹配。
    """
    script = """
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
    $sig = Get-AuthenticodeSignature -LiteralPath $env:SP_LAUNCHER_CHECK
    $product = (Get-Item -LiteralPath $env:SP_LAUNCHER_CHECK).VersionInfo.ProductName
    @{status=[int]$sig.Status; signer=$sig.SignerCertificate.Thumbprint; product=$product} | ConvertTo-Json -Compress
    """
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0"
    try:
        result = subprocess.run(
            [
                str(shell / "powershell.exe"),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            env={
                **os.environ,
                "SP_LAUNCHER_CHECK": str(path),
                "PSModulePath": str(shell / "Modules"),
            },
            capture_output=True,
            encoding="utf-8",
            check=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        signature = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError(f"无法核验启动器 {path}") from exc
    if (
        not isinstance(signature, dict)
        or signature.get("status", -1) != 0
        or str(signature.get("signer", "")).upper() not in OFFICIAL_SIGNERS
    ):
        raise RuntimeError(f"启动器签名无效或证书不受信任：{path}")
    if (
        str(signature.get("product", "")).strip().casefold()
        != LAUNCHER_PRODUCT.casefold()
    ):
        raise RuntimeError(f"启动器产品名不匹配：{path}")


def _cache_path(path):
    """缓存已核验的路径，参考上游 _update_launcher_path（L630–640）。

    Args:
        path: 已通过官方身份核验的启动器路径。
    """
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(str(path), encoding="utf8")
    except OSError as exc:
        LOG.warning("无法缓存启动器位置 %s", exc)


def launcher_path():
    """查找可执行的官方启动器。

    参考上游 _get_launcher_path（L604–629）。SP 依次检查环境变量、
    注册表和缓存，显式指定的路径无效时立即停止。

    Returns:
        Path: 已验证的官方启动器路径。

    Raises:
        RuntimeError: 指定路径无效或找不到可信启动器。
    """
    override = os.environ.get("OK_SP_LAUNCHER_PATH", "").strip()
    if override:
        path = Path(override)
        if not _valid_path(path):
            raise RuntimeError("OK_SP_LAUNCHER_PATH 必须指向官方启动器的完整路径")
        verify_launcher(path)
        return path

    for path in dict.fromkeys(_registered_paths()):
        if not _valid_path(path):
            continue
        try:
            verify_launcher(path)
        except RuntimeError as exc:
            LOG.warning("%s", exc)
            continue
        _cache_path(path)
        return path
    try:
        path = Path(CACHE.read_text(encoding="utf8").strip())
    except FileNotFoundError:
        LOG.debug("尚未缓存启动器位置")
    except (OSError, UnicodeError) as exc:
        LOG.warning("无法读取启动器缓存 %s", exc)
    else:
        if _valid_path(path):
            verify_launcher(path)
            return path
    raise RuntimeError("未找到可验证的官方启动器，请设置 OK_SP_LAUNCHER_PATH")


def game_running():
    """检查客户端进程，参考上游 _find_process（L461–464）。

    Returns:
        bool: 是否已有游戏进程，包括尚未创建窗口的进程。
    """
    import psutil

    return any(
        (p.info["name"] or "").casefold() == GAME_EXE.casefold()
        for p in psutil.process_iter(["name"])
    )


def restore(hwnd):
    """异步还原窗口，参考上游 _restore_window_if_minimized（L583–603）。

    Args:
        hwnd: 待检查的窗口句柄。

    Returns:
        bool: 是否发出了还原请求。下一轮轮询再确认窗口状态。
    """
    import win32con
    import win32gui

    if win32gui.IsIconic(hwnd):
        win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_RESTORE, 0)
        return True
    return False


def start_game(sleep=time.sleep):
    """复用或打开官方启动器，最多点击一次开始游戏。

    参考上游 _prepare_launcher（L125–159）和 _click_start_game（L191–263）。
    SP 使用 child_session_agent._launcher_control 检查并操作启动器控件。

    Args:
        sleep: 接受等待秒数的函数，冷启动时不能依赖游戏截图。

    Raises:
        RuntimeError: 启动器不可信、窗口不唯一、点击失败或等待超时。
        OSError: 无法创建启动器进程。
    """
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
        sleep(1)
    raise RuntimeError("启动器未就绪，请检查登录或更新进度")


def game_geometry():
    """读取游戏窗口，参考上游 _find_process_window（L465–500）和
    _get_window_size（L533–546）。

    Returns:
        tuple | None: 窗口记录、宽度和高度。窗口未就绪时返回 None。
    """
    from src.windows import win32_window, win32gui

    window = game_window(
        win32_window.find_all_visible_windows(),
        win32gui.GetClassName,
        allow_missing=True,
    )
    if window and not restore(window[0]):
        _, _, width, height = win32gui.GetClientRect(window[0])
        if min(width, height) > 200:
            return window, width, height
    return None


def wait_for_game(sleep, *, running):
    """等待唯一的游戏窗口就绪并绑定输入目标。

    参考上游 _wait_for_process（L412–460）和
    _wait_for_window_size_to_settle（L547–582）。冷启动要求尺寸稳定八秒。

    Args:
        sleep: 接受等待秒数的轮询函数。
        running: 启动任务执行前是否已有游戏进程。

    Returns:
        str: 绑定窗口的原始标题，保留末尾空格供 OK 匹配。

    Raises:
        RuntimeError: 窗口不唯一、身份校验失败或等待超时。
    """
    from src.windows import bind_game

    deadline = time.monotonic() + (120 if running else 600)
    stable_since = None
    previous = None
    while time.monotonic() < deadline:
        current = game_geometry()
        if current != previous:
            previous = current
            stable_since = time.monotonic()
        if current and (running or time.monotonic() - stable_since >= 8):
            return bind_game(current[0])
        sleep(1)
    raise RuntimeError("等待白银之城窗口超时，未重复点击启动器")


def enter_game(interaction, task, *, already_running):
    """复核标题页后点击，等待连续两帧确认同一任务起点。

    参考 ok-nte@7b768a5 src/tasks/BaseNTETask.py 的 check_login
    （L853–861）。SP 复用 child_session_runtime 的标题 OCR 和起点判断，
    已有游戏处于非标题页时交还所选任务。

    Args:
        interaction: 当前绑定的游戏前台交互对象。
        task: 提供截图、OCR 和等待能力的启动任务。
        already_running: 启动任务开始时游戏是否已运行。

    Raises:
        RuntimeError: 输入保护失败、画面变化或登录超时。
    """
    from src.child_session_runtime import (
        TITLE_ENTRY_CENTER,
        TITLE_LOAD_TIMEOUT,
        _task_start_page,
        _title_entry_snapshot,
    )

    from src.daily_flow.frame_gate import FrameGate
    from src.daily_flow.window_retry import WindowTemporarilyBlocked

    driver = interaction.foreground_input()
    try:
        deadline = time.monotonic() + TITLE_LOAD_TIMEOUT
        previous = None
        attempts = 0
        retry_at = 0
        paused = False

        gate = FrameGate()

        def next_frame():
            return gate.accept(
                task.next_frame(), task.executor, client_size=driver.size
            )

        def guard():
            driver.check()
            if not _title_entry_snapshot(next_frame(), task):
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
            frame = next_frame()
            # 游戏已运行时，仅在标题页进入登录流程。
            if already_running:
                if not _title_entry_snapshot(frame, task):
                    return
                already_running = False
            page = _task_start_page(frame, task)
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
                if not _title_entry_snapshot(next_frame(), task):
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
