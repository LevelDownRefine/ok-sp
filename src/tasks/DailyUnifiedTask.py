"""OK 原生一键日常入口：自动调度已获授权且已有实机证据的模块。"""
from ok import BaseTask, og
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.ui.qt.kit import icon

from src.daily_flow.actions import ActionGateway
from src.daily_flow.journal import ActionJournal
from src.daily_flow.local_profile import load_local_profiles
from src.daily_flow.modules.estate import EstateModule
from src.daily_flow.modules.mail import MailModule
from src.daily_flow.modules.unavailable import UnavailableModule
from src.daily_flow.modules.signin import SignInModule
from src.daily_flow.orchestrator import DailyOrchestrator


class DailyUnifiedTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '一键日常'
        self.description = (
            '自动执行已获授权且具备实机闭环证据的日常模块；其他模块明确显示未实现，'
            '不会伪装成自动完成。默认未授权，不发送任何输入。')
        self.default_config.update({
            '自动执行授权': False,
            '城市地产': True,
            '活动签到': True,
            '城中漫游/足迹': True,
            '邮件': True,
            '历练': True,
            '保存执行报告': True,
            '总超时（秒）': 600,
        })
        self.config_type['总超时（秒）'] = {'min': 60, 'max': 3600}

    def build_modules(self):
        try:
            profiles = load_local_profiles()
        except ValueError as error:
            self.log_warning(f'本地测试配置无效，全部保持锁定：{error}', screenshot=False)
            profiles = {}
        return [
            EstateModule(),
            SignInModule(profiles.get('signin')),
            UnavailableModule('roam', '城中漫游/足迹', 30),
            MailModule(profiles.get('mail')),
            UnavailableModule('training', '历练', 50),
        ]

    def check_runtime(self):
        if self.executor.exit_event.is_set():
            raise FinishedException()
        if getattr(self, 'exit_after_task', False) or getattr(self, 'config', {}).get('Exit After Task'):
            self.log_warning('一键日常不允许完成后退出游戏，请先关闭该设置。', screenshot=False)
            raise TaskDisabledException()
        self.executor.check_enabled()

    def run(self):
        config = getattr(self, 'config', None) or dict(self.default_config)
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
