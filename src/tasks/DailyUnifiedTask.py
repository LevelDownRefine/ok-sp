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
from src.daily_flow.orchestrator import DailyOrchestrator


class DailyUnifiedTask(BaseTask):
    manual_daily = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '一键日常'
        self.description = '从大世界或主菜单开始，依次处理勾选的地产、签到、邮件、漫游及侦探行令。运行时请勿操作键鼠。'
        self.default_config.update({
            '城市地产': True,
            '活动签到': True,
            '邮件': True,
            '城中漫游/足迹': True,
            '侦探行令': False,
            '保存执行报告': True,
            '总超时（秒）': 600,
        })
        self.config_type['总超时（秒）'] = {'min': 60, 'max': 3600}

    def build_modules(self):
        try:
            profiles = load_local_profiles()
        except ValueError as error:
            self.log_warning(f'本地配置无效，签到、邮件、漫游和行令不运行：{error}', screenshot=False)
            profiles = {}
        return [
            EstateModule(),
            SignInModule(profiles.get('signin')),
            MailModule(profiles.get('mail')),
            RoamModule(profiles.get('roam')),
            DetectiveModule(profiles.get('detective')),
        ]

    def check_runtime(self):
        if self.executor.exit_event.is_set():
            raise FinishedException()
        if getattr(self, 'exit_after_task', False) or getattr(self, 'config', {}).get('Exit After Task'):
            self.log_warning('一键日常不允许完成后退出游戏，请先关闭该设置。', screenshot=False)
            raise TaskDisabledException()
        self.executor.check_enabled()

    def prepare_daily(self, lease, journal):
        if not battle_mode.available():
            self.info_set('操作模式', '缺少设置模板，未切换')
            return
        self.check_runtime()
        journal.assert_clear()
        native = self.executor.interaction.estate_input()
        try:
            battle_mode.ensure_simple(self, native, lease, journal)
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
