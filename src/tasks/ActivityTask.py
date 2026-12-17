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
        self.default_config.update({'领取次数': 0, '通关后进入下一关': True, '当前关为末关': False,
                                    '末关额外次数': 0, '总超时（秒）': 900})
        self.config_type['领取次数'] = {'min': 0, 'max': 10}
        self.config_description['领取次数'] = '0 不领奖。大于 0 时按已核验次数重开当前关，达到次数即停。'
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
        self.description = '从大世界、主菜单、咖啡机或日常营业中启动。日常每次领取消耗 20 点空闲行程。'
        self.default_config[coffee.PEAK_OPTION] = False
        self.config_description[coffee.PEAK_OPTION] = '打开游戏中的峰值营业页，启动本任务后在游戏中手动点开始制作。仅接手已识别的配方/制作步骤，不自动进场或领奖。'

    def run(self):
        self.templates = coffee.templates(required_only=True)
        if self.config.get(coffee.PEAK_OPTION) is True:
            self.templates += ['sp_auto_coffee_peak_tab', 'sp_auto_coffee_peak_title']
        super().run()


class VineTask(_ActivityTask):
    title, mode, player = '红藤秘弈', 'vine', vine.Player
    start_page = '「红蔷薇」关卡选择或牌局中'
    templates = ['sp_auto_'+key for key in vine.NEEDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.description = '从大世界、主菜单或红蔷薇牌局启动，优先续局。每次领取消耗 5 点空闲行程，失败结算也会领取。'
        self.default_config['使用秘密线索升级牌型'] = False
        self.config_description['使用秘密线索升级牌型'] = '每次桌边服务至多用 3 枚本局线索升级一次，不刷新。与空闲行程领奖分开。'

    def run(self):
        from ok import og
        from src.daily_flow.modules import vine_reward, vine_shop
        self.vine_retry = og.global_config.get_config('高级')
        self.templates = ['sp_auto_'+key for key in vine.NEEDS + (
            vine_reward.NEEDS if self.config['领取次数'] else ()) + (
            vine_shop.NEEDS if self.config.get(vine_shop.OPTION) is True else ())]
        super().run()


class RidingTask(_ActivityTask):
    title, mode, player = '皇家骑术竞技赛', 'riding', riding.Player
    start_page = '已选中的「白日大道教堂北区」或比赛中'
    templates = ['sp_auto_'+key for key in riding.NEEDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_config['仅测试首圈'] = False
        self.default_config['两圈核验（实验）'] = False
        self.config_description['两圈核验（实验）'] = '用圈数和冲线标志复核，丢失或矛盾时松键。仅白日大道教堂北区，尚未 Windows 实测。'
        self.description = '从大世界、主菜单或白日大道教堂北区启动。默认两圈，满绿条加速。每次领取消耗 25 点空闲行程。'

    def run(self):
        from src.daily_flow.modules import riding_reward
        self.templates = ['sp_auto_'+key for key in riding.NEEDS + (
            riding.LAP_NEEDS if (self.config['仅测试首圈'] or self.config.get('两圈核验（实验）')) else ()) + (
            riding_reward.NEEDS if self.config['领取次数'] else ())]
        super().run()
