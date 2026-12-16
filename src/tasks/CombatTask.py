"""独立手动入口。仅在玩家进入限时战斗后运行。"""
from ok import BaseTask
from ok.task.exceptions import TaskDisabledException
from ok.ui.qt.kit import icon

from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.combat import ATTACK, LOCK_ONCE, OPTIONAL, SINGLE, run_combat


class CombatTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动战斗（单场测试）'
        self.description = '进入战斗后手动启动。默认限时场景，露天 0/1 需另行勾选。不会自动进关或领奖。'
        self.default_config.update({'大招 Q': True, '技能 E': True, ATTACK: False, LOCK_ONCE: False, SINGLE: False,
                                    **dict.fromkeys(OPTIONAL.values(), False), '总超时（秒）': 300})
        self.config_type['总超时（秒）'] = {'min': 10, 'max': 900}

    def check_exit_policy(self):
        if (getattr(self, 'exit_after_task', False)
                or getattr(self.executor, 'exit_after_task', False)
                or self.config.get('Exit After Task')):
            self.log_warning('战斗任务不允许完成后退出游戏，请先关闭该设置。', screenshot=False)
            raise TaskDisabledException()

    def run(self):
        self.check_exit_policy()
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.estate_input()
            try:
                result = run_combat(self, native, lease, journal)
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
