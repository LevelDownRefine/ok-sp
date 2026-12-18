"""希尔伯特旅馆独立实验入口。"""
from time import monotonic

from src.tasks.CombatTask import CombatTask
from src.daily_flow.modules import combat, hotel_difficulty
from src.daily_flow.modules.hotel import run_hotel


class HotelTask(CombatTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '希尔伯特旅馆（实验）'
        self.description = ('从大世界、主菜单或旅馆大厅开始。按设置选择辉煌岁月难度，优先走战斗门，'
                            '催化剂和礼宾卡选中间项。消费与结算请手动处理。按住 F10 停止。')
        for option in (combat.SINGLE, '大招 Q', '技能 E'):
            self.default_config.pop(option, None)
        hotel_difficulty.configure(self)
        self.default_config[combat.OPTIONAL['parry']] = True
        self.default_config['总超时（秒）'] = 1800
        self.config_type['总超时（秒）'] = {'min':60, 'max':5400}
        self._hotel_deadline = None

    def check_exit_policy(self):
        super().check_exit_policy()
        if self._hotel_deadline is not None and monotonic() >= self._hotel_deadline:
            raise RuntimeError('旅馆任务达到总超时')

    def run_flow(self, native, lease, journal):
        self._hotel_deadline = monotonic() + int(self.config['总超时（秒）'])
        try:
            return run_hotel(self, native, lease, journal)
        finally:
            self._hotel_deadline = None
