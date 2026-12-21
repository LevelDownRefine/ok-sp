"""普通桌面 CLI 的前置任务。"""

from ok import BaseTask
from ok.core.events import communicate
from ok.task.exceptions import FinishedException

from src.launcher import enter_game, game_running, start_game, wait_for_game
from src.windows import focus_game, game_config


class LauncherTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "启动游戏"
        self.enable_after_start = True
        self.visible = False

    def run(self):
        try:
            running = game_running()
            if not running:
                start_game(self._sleep_for_window_poll)
            self._wait_for_game_and_capture(running)
            interaction = self.executor.interaction
            hwnd = interaction.capture.hwnd_window.hwnd
            self.log_info(f"游戏截图已连接，切换前台 hwnd={hwnd}")
            focus_game(hwnd)
            enter_game(interaction, self, already_running=running)
        except FinishedException:
            raise
        except Exception as exc:
            if self.exit_after_task or any(
                task.enabled and task.exit_after_task
                for task in self.executor.onetime_tasks
            ):
                self.log_error("启动游戏失败，按任务退出设置关闭助手", exc, notify=True)
                communicate.quit.emit()
                raise FinishedException() from exc
            # OK 默认会继续执行队列，登录失败时不能向后续任务放行。
            for task in self.executor.onetime_tasks:
                if task is not self and task.enabled:
                    task.disable()
            raise

    def _sleep_for_window_poll(self, seconds):
        # OK 的任务 sleep 会等待截图可用，冷启动时还没有可截图的窗口。
        while seconds > 0:
            self.executor.check_enabled(check_pause=False)
            step = min(seconds, 0.1)
            if self.executor.exit_event.wait(step):
                raise FinishedException()
            if not (self.paused or self.executor.paused):
                seconds -= step
        self.executor.check_enabled(check_pause=False)

    def _wait_for_game_and_capture(self, running):
        for attempt in range(3):
            title = wait_for_game(self._sleep_for_window_poll, running=running)
            window = game_config(title)["windows"]
            for key in ("capture_method", "interaction"):
                window[key] = window[key][0]
            try:
                self.ensure_capture({"windows": window})
                break
            except Exception as exc:
                # OK 3.0.26 在窗口重建时只抛出普通 Exception。
                if str(exc) != "Cannot find window" or attempt == 2:
                    raise
                self.log_info("游戏窗口已变化，重新绑定截图")
                self._sleep_for_window_poll(1)
        if self.executor.next_frame(time_out=10) is None:
            raise RuntimeError("等待游戏截图超时，未发送输入")
