"""一场已验证布局的历练，复用战斗入口的窗口检查与配置。"""
from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import training_run, combat
from src.tasks.CombatTask import CombatTask


class TrainingTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动历练（实战锻炼·三阶）'
        self.description = '从日常筹备、培养目标或三阶详情开始。双倍领奖最多一次。战斗中接入只完成本场战斗。'
        self.default_config.pop(combat.SINGLE, None)
        self.default_config.update({training_run.ALLOW: False, training_run.BUDGET: 0})
        self.config_type[training_run.BUDGET] = {'min': 0, 'max': 60}

    def run(self):
        self.check_exit_policy()
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.estate_input()
            try:
                result = training_run.run_training(self, native, lease, journal)
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
