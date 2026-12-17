"""一场已验证布局的历练，复用战斗入口的窗口检查与配置。"""
from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import training_run, combat
from src.daily_flow.modules.training_nav import prepare
from src.tasks.CombatTask import CombatTask


class TrainingTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动历练（自选副本·三阶）'
        self.description = '从大世界、主菜单或历练页开始。只打所选目标一场，双倍领奖一次需 60 精力。战斗中接手不领奖。'
        self.default_config.pop(combat.SINGLE, None)
        self.default_config[combat.ATTACK] = True
        training_run.configure(self)

    def run(self):
        self.check_exit_policy()
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.estate_input()
            try:
                target = self.config.get(training_run.TARGET, training_run.EXERCISE)
                result = training_run.run_training(self, native, lease, journal, prepare=prepare, target=target)
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
