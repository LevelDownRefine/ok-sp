"""普通桌面 CLI 的前置任务。"""

from ok import BaseTask

from src.launcher import connect_task, enter_game, wait_for_capture
from src.windows import focus_game, 地产前台键鼠


class LauncherTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "启动游戏"
        self.enable_after_start = True
        self.visible = False

    def run(self):
        try:
            config, running = connect_task(self.sleep)
            # ensure_capture 接受单个截图方式和交互类，区别于应用的候选列表。
            config["windows"].update(capture_method="WGC", interaction=地产前台键鼠)
            self.ensure_capture(config)
            wait_for_capture(self.executor)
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
