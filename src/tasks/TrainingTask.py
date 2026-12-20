"""一场已验证布局的历练，复用战斗入口的窗口检查与配置。"""
from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import training_run, combat
from src.daily_flow.modules.training_nav import prepare
from src.tasks.CombatTask import CombatTask


class TrainingTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动历练（最高已解锁）'
        self.description = ('从大世界、主菜单或历练页开始。自动打最高已解锁难度一场。授权后默认单倍 30 精力，可选双倍 60 精力。'
                            '运行开始时显示本轮预计最多消耗。战斗中接手不领奖。')
        self.default_config.pop(combat.SINGLE, None)
        self.default_config[combat.ATTACK] = True
        training_run.configure(self)

    def run(self):
        self.check_exit_policy()
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.foreground_input()
            try:
                self.info_set(training_run.ESTIMATE, training_run.estimate(self.config).text())
                target = training_run.training_options.selected(self.config)
                if target not in training_run.TARGETS:
                    self.info_set('结果','重案回顾目前不自动进入编队' if target == '永恒与瞬息' else '请先选择分类和副本')
                    return
                try:
                    result = training_run.run_training(self, native, lease, journal, prepare=prepare, target=target)
                except training_run.TrainingSkip as error:
                    result = f'未继续历练，{error}'
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
