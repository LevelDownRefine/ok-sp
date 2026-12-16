"""独立手动入口。仅在玩家进入限时战斗后运行。"""
from ok import BaseTask
from ok.ui.qt.kit import icon

from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.combat import ATTACK, OPTIONAL, run_combat


class CombatTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '限时自动战斗'
        self.description = '在限时战斗中启动。仅适配已采样的角色与技能栏，不进入关卡、不领奖。'
        self.default_config.update({'大招 Q': True, '技能 E': True, ATTACK: False,
                                    **dict.fromkeys(OPTIONAL.values(), False), '总超时（秒）': 300})
        self.config_type['总超时（秒）'] = {'min': 10, 'max': 900}

    def run(self):
        journal = ActionJournal()
        with acquire_window_lease() as lease:
            journal.assert_clear()
            native = self.executor.interaction.estate_input()
            try:
                self.info_set('结果', run_combat(self, native, lease, journal))
            finally:
                monitors = native.hwnd_window.visible_monitors
                if native in monitors:
                    monitors.remove(native)
