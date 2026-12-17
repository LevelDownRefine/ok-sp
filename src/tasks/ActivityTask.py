"""独立活动入口。支持大世界、主菜单或现场接手。"""
from ok import BaseTask
from ok.ui.qt.kit import icon

from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.activities import run_activity
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules import coffee, riding, vine


class _ActivityTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = self.title
        self.icon = icon('scan')
        self.description = f'从大世界、主菜单、{self.start_page}启动。结算不领取消耗空闲行程的奖励。'
        self.default_config.update({'通关后进入下一关': True, '当前关为末关': False,
                                    '末关额外次数': 0, '总超时（秒）': 900})
        self.config_type['末关额外次数'] = {'min': 0, 'max': 30}
        self.config_type['总超时（秒）'] = {'min': 30, 'max': 7200}

    def run(self):
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.estate_input()
            try:
                status = run_activity(self, native, lease, journal, self.mode,
                                      self.player, self.templates)
                self.info_set('结果', status)
                self.log_info(status)
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)


class CoffeeTask(_ActivityTask):
    title, mode, player = '咖啡工坊', 'coffee', coffee.Player
    start_page = '已选中的「理论与实践」或营业中'
    templates = coffee.templates(required_only=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.description = '从大世界、主菜单、咖啡机或营业中启动。默认只做一局。领奖须开启并设置行程上限，每次 20。'
        self.default_config.update({'本轮最多局数': 1, '自动领取咖啡奖励': False, '本轮空闲行程上限': 0})
        self.config_type['本轮最多局数'] = {'min': 1, 'max': 31}
        self.config_type['本轮空闲行程上限'] = {'min': 0, 'max': 300}


class VineTask(_ActivityTask):
    title, mode, player = '红藤秘弈', 'vine', vine.Player
    start_page = '「红蔷薇」关卡选择或牌局中'
    templates = ['sp_auto_'+key for key in vine.NEEDS]


class RidingTask(_ActivityTask):
    title, mode, player = '皇家骑术竞技赛', 'riding', riding.Player
    start_page = '已选中的「白日大道教堂北区」或比赛中'
    templates = ['sp_auto_'+key for key in riding.NEEDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_config['仅测试首圈'] = True
        self.description = '从大世界、主菜单或白日大道教堂北区赛前及首圈启动。默认过首圈后停手，请及时接管。'

    def run(self):
        self.templates = ['sp_auto_'+key for key in riding.NEEDS + (
            riding.LAP_NEEDS if self.config['仅测试首圈'] else ())]
        super().run()
