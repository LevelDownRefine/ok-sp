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
            native = self.executor.interaction.foreground_input()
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
    start_page = '营业列表或制作中'
    templates = coffee.templates(required_only=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.description = '从大世界、主菜单、咖啡机或营业列表启动。默认不领奖，仅支持核验消耗 20 点行程的单笔奖励。'
        self.default_config.update({coffee.MODE: coffee.DAILY, coffee.END: False, coffee.REPLAY: False})
        self.config_type[coffee.MODE] = {'type': 'drop_down', 'options': list(coffee.MODES),
                                         'sub_configs': {coffee.FAST: [coffee.END]}}
        self.config_description[coffee.MODE] = '未通关模式选择首个已解锁的零星关卡。五杯速刷仅从「理论与实践」新开局。'
        self.config_description[coffee.END] = '仅限五杯速刷。第六单出现后暂停、退出经营并确认结束，可能影响评分和奖励。'
        self.config_description['领取次数'] = '0 不领。每次仅允许消耗 20 行程，核验后才继续；不补充行程。'
        self.config_description['通关后进入下一关'] = '未通关模式在领奖核验后返回列表选下一关，达到领取次数即停。'
        self.config_description[coffee.REPLAY] = '领取次数为 0 且标记末关时，允许放弃当前未领奖励并按末关额外次数重开。'


class VineTask(_ActivityTask):
    title, mode, player = '红藤秘弈', 'vine', vine.Player
    start_page = '「红蔷薇」关卡选择或牌局中'
    templates = ['sp_auto_'+key for key in vine.NEEDS]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.description = '从大世界、主菜单或红蔷薇牌局启动，优先续局。每次领取消耗 5 点空闲行程，失败结算也会领取。'
        self.default_config['使用秘密线索升级牌型'] = False
        self.default_config[vine.RETRY_OPTION] = 3
        self.config_type[vine.RETRY_OPTION] = {'min': 0, 'max': 4}
        self.config_description[vine.RETRY_OPTION] = '领取次数为 0 时，失败后最多免费重开几次。0 关闭；通关后重新计数。'
        self.config_description['通关后进入下一关'] = '领取次数为 0 时，胜利后跳过行程奖励，退出结算并挑战新解锁的难度。标记末关后不自动切关。'
        self.config_description['使用秘密线索升级牌型'] = '仅用本局线索，按常用牌型、知情者组合和余额选择升级或知情者，再考虑火漆印章。逐笔核实，不刷新。与行程领奖分开。'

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
        self.description = '从大世界、主菜单或白日大道教堂北区启动。默认两圈，满绿条加速。每次领取消耗 25 点空闲行程。'

    def run(self):
        from src.daily_flow.modules import riding_reward
        self.templates = ['sp_auto_'+key for key in riding.NEEDS + (
            riding.LAP_NEEDS if self.config['仅测试首圈'] else ()) + (
            riding_reward.NEEDS if self.config['领取次数'] else ())]
        super().run()
