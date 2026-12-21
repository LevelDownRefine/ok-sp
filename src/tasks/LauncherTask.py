"""普通桌面 CLI 的前置任务。"""

import time

from ok import BaseTask
from ok.core.events import communicate
from ok.task.exceptions import FinishedException
from ok.util.process import WINDOWS_START_METHOD_OS_STARTFILE, execute, get_path

from src.child_session_agent import _launcher_control
from src.launcher import enter_game, game_geometry, game_running, launcher_path, restore
from src.resolution import unsupported_reason
from src.windows import bind_game, focus_game, game_config


class LauncherTask(BaseTask):
    """在普通桌面任务前启动白银之城并确认游戏画面。

    下列行号固定引用 BnanZ0/ok-nte@7b768a5 的启动任务。
    https://github.com/BnanZ0/ok-nte/blob/7b768a5/src/tasks/onetime/LauncherTask.py
    """

    def __init__(self, *args, **kwargs):
        """注册自动运行且不在任务列表显示的启动任务。

        参考上游 LauncherTask.__init__（L63–69）。

        Args:
            *args: 传给 OK BaseTask 的位置参数。
            **kwargs: 传给 OK BaseTask 的关键字参数。
        """
        super().__init__(*args, **kwargs)
        self.name = "启动游戏"
        self.enable_after_start = True
        self.visible = False

    def run(self):
        """连接已有游戏或通过官方启动器启动游戏，然后检查登录状态。

        参考上游 run、_has_exit_after_task 和 do_run（L71–124）。
        未指定退出时取消后续任务，避免恢复队列后跳过登录检查。

        Raises:
            FinishedException: 框架请求结束，或启动失败且任务指定了退出。
            RuntimeError: 启动、截图或登录检查失败。
        """
        try:
            self.do_run()
        except FinishedException:
            raise
        except Exception as exc:
            if self._has_exit_after_task():
                self.log_error("启动游戏失败，按任务退出设置关闭助手", exc, notify=True)
                communicate.quit.emit()
                raise FinishedException() from exc
            # OK 默认会继续执行队列，登录失败时不能向后续任务放行。
            for task in self.executor.onetime_tasks:
                if task is not self and task.enabled:
                    task.disable()
            raise

    def _has_exit_after_task(self):
        """检查退出设置，参考上游 _has_exit_after_task（L88–95）。

        Returns:
            bool: 启动任务或任一已启用的一次性任务是否要求结束后退出。
        """
        return self.exit_after_task or any(
            task.enabled and task.exit_after_task
            for task in self.executor.onetime_tasks
        )

    def do_run(self):
        """按上游 do_run（L97–124）复用游戏进程或启动官方程序。

        SP 在截图就绪后集中处理登录，避免各业务任务重复判断标题页。

        Raises:
            RuntimeError: 启动器操作、截图绑定或登录确认失败。
        """
        running = game_running()
        if not running:
            self._start_game()
        self._wait_for_game_and_capture(running)
        interaction = self.executor.interaction
        hwnd = interaction.capture.hwnd_window.hwnd
        self.log_info(f"游戏截图已连接，切换前台 hwnd={hwnd}")
        focus_game(hwnd)
        enter_game(interaction, self, already_running=running)

    def _start_game(self):
        """复用或打开官方启动器，最多点击一次开始游戏。

        参考上游 _prepare_launcher（L125–159）和 _click_start_game（L191–263）。
        SP 使用 child_session_agent._launcher_control 检查并操作启动器控件。

        Raises:
            RuntimeError: 启动器不可信、窗口不唯一、点击失败或等待超时。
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
                    path = str(launcher_path())
                    # OK 会拆分命令行，确保执行目标仍是刚核验的文件。
                    if get_path(path) != path or not execute(
                        path, start_method=WINDOWS_START_METHOD_OS_STARTFILE
                    ):
                        raise RuntimeError(f"无法启动官方启动器：{path}")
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
            self._sleep_for_window_poll(1)
        raise RuntimeError("启动器未就绪，请检查登录或更新进度")

    def _wait_for_game(self, running):
        """等待唯一的游戏窗口就绪并绑定输入目标。

        参考上游 _wait_for_process（L412–460）和
        _wait_for_window_size_to_settle（L547–582）。冷启动要求尺寸稳定八秒。

        Args:
            running: 启动任务执行前是否已有游戏进程。

        Returns:
            str: 绑定窗口的原始标题，保留末尾空格供 OK 匹配。

        Raises:
            RuntimeError: 窗口不唯一、身份校验失败或等待超时。
        """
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
            self._sleep_for_window_poll(1)
        raise RuntimeError("等待白银之城窗口超时，未重复点击启动器")

    def _sleep_for_window_poll(self, seconds):
        """在截图尚不可用时等待，响应暂停、停止和退出。

        参考上游 _sleep_for_window_poll（L346–359），用退出事件唤醒等待。

        Args:
            seconds: 等待秒数，不计入暂停时间。

        Raises:
            FinishedException: 执行器请求退出。
        """
        while seconds > 0:
            self.executor.check_enabled(check_pause=False)
            step = min(seconds, 0.1)
            if self.executor.exit_event.wait(step):
                raise FinishedException()
            if not (self.paused or self.executor.paused):
                seconds -= step
        self.executor.check_enabled(check_pause=False)

    def _capture_game(self, title):
        """切换至游戏截图，参考上游 _capture_game（L161–166）。

        Args:
            title: 已绑定的游戏窗口原始标题。
        """
        window = game_config(title)["windows"]
        for key in ("capture_method", "interaction"):
            window[key] = window[key][0]
        self.ensure_capture({"windows": window})

    def _wait_for_game_and_capture(self, running):
        """绑定游戏窗口并切换截图，窗口重建时最多尝试三次。

        参考上游 _capture_game（L161–166）和 _wait_for_game_and_capture
        （L373–391）。重试只重新绑定窗口，不再次操作启动器。

        Args:
            running: 进入任务时游戏进程是否已经存在。

        Raises:
            RuntimeError: 等待窗口超时或首帧不可用。
        """
        for attempt in range(3):
            title = self._wait_for_game(running)
            try:
                self._capture_game(title)
                break
            except Exception as exc:
                # OK 3.0.26 在窗口重建时只抛出普通 Exception。
                if str(exc) != "Cannot find window" or attempt == 2:
                    raise
                self.log_info("游戏窗口已变化，重新绑定截图")
                self._sleep_for_window_poll(1)
        self._wait_for_capture()

    def _wait_for_capture(self):
        """在十秒内恢复截图连接并校验首帧尺寸。

        参考上游 _wait_for_game_and_capture（L392–410）。断连时每隔
        1.5 秒请求 OK 刷新设备。首帧沿用白银之城的尺寸和宽高比限制。

        Raises:
            RuntimeError: 连接或取帧超时，或首帧尺寸不受支持。
        """
        deadline = time.monotonic() + 10
        while not self.executor.connected():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("等待游戏截图连接超时，未发送输入")
            self.executor.device_manager.refresh()
            self._sleep_for_window_poll(min(1.5, remaining))

        remaining = deadline - time.monotonic()
        frame = self.executor.next_frame(time_out=remaining) if remaining > 0 else None
        if frame is None:
            raise RuntimeError("等待游戏截图超时，未发送输入")
        reason = unsupported_reason(frame.shape[:2][::-1])
        if reason:
            raise RuntimeError(f"不支持的截图尺寸：{reason}")
