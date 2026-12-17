"""OK 原生一键日常入口：每次点击运行执行一轮。"""
from ok import BaseTask, og
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.ui.qt.kit import icon

from src.daily_flow.actions import ActionGateway
from src.daily_flow import battle_mode
from src.daily_flow.journal import ActionJournal
from src.daily_flow.local_profile import load_local_profiles
from src.daily_flow.modules.estate import EstateModule
from src.daily_flow.modules.detective import DetectiveModule
from src.daily_flow.modules.mail import MailModule
from src.daily_flow.modules.roam import RoamModule
from src.daily_flow.modules.signin import SignInModule
from src.daily_flow.modules import combat, training_run
from src.daily_flow.modules.daily_training import DailyTraining
from src.daily_flow.orchestrator import DailyOrchestrator


class DailyUnifiedTask(BaseTask):
    manual_daily = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '一键日常'
        self.description = '从大世界或主菜单开始。历练默认不刷，仅支持直接传送。选择目标并授权 60 精力后最多双倍领奖一次。'
        self.default_config.update({
            '城市地产': True,
            '活动签到': True,
            '邮件': True,
        })
        training_run.configure(self, daily=True)
        self.default_config.update({
            combat.ATTACK: True,
            combat.OPTIONAL['parry']: False,
            '城中漫游/足迹': True,
            '侦探行令': False,
            '保存执行报告': True,
            '总超时（秒）': 600,
        })
        self.config_type['总超时（秒）'] = {'min': 60, 'max': 3600}
        if hasattr(self, 'config_description'):
            self.config_description[combat.ATTACK] = '仅在本轮主动选择并授权历练时生效。'

    def build_modules(self):
        try:
            profiles = load_local_profiles()
        except ValueError as error:
            self.log_warning(f'本地配置无效，签到、邮件、漫游和行令不运行：{error}', screenshot=False)
            profiles = {}
        config = getattr(self, 'config', None) or self.default_config
        target = config.get(training_run.TARGET, training_run.OFF)
        return [
            EstateModule(),
            SignInModule(profiles.get('signin')),
            MailModule(profiles.get('mail')),
            *([DailyTraining(target)] if target != training_run.OFF else []),
            RoamModule(profiles.get('roam')),
            DetectiveModule(profiles.get('detective')),
        ]

    def check_exit_policy(self):
        if self.executor.exit_event.is_set():
            raise FinishedException()
        if (getattr(self, 'exit_after_task', False) or getattr(self.executor, 'exit_after_task', False)
                or getattr(self, 'config', {}).get('Exit After Task')):
            self.log_warning('一键日常不允许完成后退出游戏，请先关闭该设置。', screenshot=False)
            raise TaskDisabledException()
        gateway = getattr(self, '_training_gateway', None)
        if gateway is not None and gateway.expired():
            raise RuntimeError('一键日常总超时，停止历练')

    def check_runtime(self):
        self.check_exit_policy()
        self.executor.check_enabled()

    def prepare_daily(self, lease, journal):
        self._daily_simple_confirmed = False
        target = self.config.get(training_run.TARGET, training_run.OFF)
        if target != training_run.OFF:
            if target not in training_run.TARGETS:
                raise RuntimeError('历练目标未核验，请重新选择目标或设为“不刷”')
            if not training_run.authorized(self):
                raise RuntimeError('所选历练需授权一次双倍领奖并设置精力上限 60，或选择“不刷”')
        if not battle_mode.available():
            if target != training_run.OFF:
                raise RuntimeError('缺少简化模式模板，未启动历练')
            self.info_set('操作模式', '缺少设置模板，未切换')
            return
        self.check_runtime()
        journal.assert_clear()
        native = self.executor.interaction.estate_input()
        try:
            battle_mode.ensure_simple(self, native, lease, journal)
            self._daily_simple_confirmed = True
        finally:
            if native in native.hwnd_window.visible_monitors:
                native.hwnd_window.visible_monitors.remove(native)

    def run(self):
        config = dict(getattr(self, 'config', None) or self.default_config)
        # 一次性手动任务。显式禁用始终优先，旧设置无需迁移。
        config.setdefault('自动执行授权', True)
        config.setdefault('侦探行令', False)
        self.check_runtime()
        journal = ActionJournal()
        gateway = ActionGateway(self, journal)
        orchestrator = DailyOrchestrator(
            self, self.build_modules(), gateway, config=config,
            propagate_exceptions=(FinishedException, TaskDisabledException))
        report = orchestrator.run()
        if config.get('保存执行报告', True):
            try:
                path = report.save()
                self.info_set('执行报告', str(path))
            except OSError as error:
                report.notes.append(f'报告保存失败：{type(error).__name__}')
                self.log_warning(f'执行报告写入失败：{type(error).__name__}', screenshot=False)
        self.info_set('任务结果', report.summary())
        og.my_app.ready.emit(None, report.to_observation())
