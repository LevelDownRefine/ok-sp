"""已验证布局的历练，复用战斗入口的窗口检查与配置。默认单场，可按场数和总预算连续挑战。"""
from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import training_run, combat
from src.daily_flow.modules.training_nav import prepare
from src.tasks.CombatTask import CombatTask


class TrainingTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动历练（最高已解锁）'
        self.description = ('从大世界、主菜单或历练页开始。自动打最高已解锁难度，默认一场。授权后默认单倍 30 精力，可选双倍 60 精力。'
                            '可设连续挑战场数、本轮总预算（含首场）和预留精力。运行开始时显示本轮预计最多消耗。战斗中接手不领奖，也不续战。')
        self.default_config.pop(combat.SINGLE, None)
        self.default_config[combat.ATTACK] = True
        training_run.configure(self)

    def _show_rounds(self, receipt, reason):
        if receipt.planned_runs is None:  # 场数或预算设置未通过，未读出计划场数
            self.info_set(training_run.VERIFIED, '未开始')
        else:
            verified = sum(r.verified for r in receipt.rounds)
            self.info_set(training_run.VERIFIED, f'{verified}/{receipt.planned_runs}')
        if reason:
            self.info_set(training_run.STOP, reason)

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
                receipt = training_run.TrainingReceipt(planned_runs=None)  # run_training 读出策略后写入
                try:
                    result = training_run.run_training(self, native, lease, journal, prepare=prepare,
                                                       target=target, receipt=receipt)
                except training_run.TrainingSkip as error:
                    result = f'未继续历练，{error}'
                    if receipt.planned_runs is None:
                        self._show_rounds(receipt, str(error))
                except Exception as error:
                    # 窗口失效、用户停止或回执不明：只显示进度和原因，异常照常上抛，不重试。
                    self._show_rounds(receipt, str(error) or type(error).__name__)
                    raise
                if receipt.planned_runs is not None:
                    verified = sum(r.verified for r in receipt.rounds)
                    self._show_rounds(receipt, None if verified >= receipt.planned_runs
                                      else str(result).splitlines()[-1])
                self.check_exit_policy()
                self.info_set('结果', result)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
