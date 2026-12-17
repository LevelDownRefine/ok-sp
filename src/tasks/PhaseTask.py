"""可选的阶段计划实验入口；须先手动打开此页面。"""
from time import monotonic

from ok import BaseTask
from ok.task.exceptions import FinishedException, TaskDisabledException

from src.daily_flow.actions import ActionGateway, acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.phase import PhaseModule


class PhaseTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '阶段计划领取（实验）'
        self.description = '先打开阶段计划并保留可见卡片。只领当前阶段明确可领取的事件，不点前往、不领阶段总奖励。'
        self.default_config['自动执行授权'] = False

    def check_runtime(self):
        if self.executor.exit_event.is_set():
            raise FinishedException()
        if (getattr(self, 'exit_after_task', False) or getattr(self.executor, 'exit_after_task', False)
                or self.config.get('Exit After Task')):
            self.log_warning('请先关闭完成后退出游戏。', screenshot=False)
            raise TaskDisabledException()
        self.executor.check_enabled()

    def run(self):
        self.check_runtime()
        gateway = ActionGateway(self, ActionJournal())
        gateway.deadline = monotonic() + 120
        with acquire_window_lease() as lease:
            result = PhaseModule().run(self, lease, gateway)
        self.info_set('任务结果', result.note)
