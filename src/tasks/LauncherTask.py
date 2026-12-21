"""普通桌面 CLI 的前置任务。"""

from ok import BaseTask

from src.launcher import connect_task, enter_game
from src.windows import focus_game, game_config


class LauncherTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "启动游戏"
        self.enable_after_start = True
        self.visible = False

    def run(self):
        try:
            title, running = connect_task(self.sleep)
            # OK 初始化用候选列表，切换截图时使用具体的截图方式和交互类。
            window = game_config(title)["windows"]
            for key in ("capture_method", "interaction"):
                window[key] = window[key][0]
            self.ensure_capture({"windows": window})
            if self.executor.next_frame(time_out=10) is None:
                raise RuntimeError("等待游戏截图超时，未发送输入")
            interaction = self.executor.interaction
            hwnd = interaction.capture.hwnd_window.hwnd
            self.log_info(f"游戏截图已连接，切换前台 hwnd={hwnd}")
            focus_game(hwnd)
            enter_game(interaction, self, already_running=running)
        except Exception:
            # OK 默认会继续执行队列，登录失败时不能向后续任务放行。
            for task in self.executor.onetime_tasks:
                if task is not self and task.enabled:
                    task.disable()
            raise
