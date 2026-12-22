
from ok import BaseTask, og
from ok.ui.qt.kit import icon
import psutil
import pywintypes

from src.daily_flow.actions import ActionGateway, acquire_window_lease
from src.daily_flow.estate_runner import run_estate_cycle
from src.daily_flow.journal import ActionJournal, NoPendingJournal
from src.estate_local import LocalInput
from src.estate_live import integrity
from src.estate_run import EstateRun


class AutoEstateTask(BaseTask):
    scope = '独立窗口'
    live = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动地产收益领取（独立窗口）'
        self.description = '从主界面自动导航、领取、确认状态并返回。仅操作本次创建的测试窗口。'

    def run(self):
        flow = EstateRun()
        driver = None
        try:
            with acquire_window_lease() as lease:
                try:
                    journal = ActionJournal() if self.live else NoPendingJournal()
                    if self.live:
                        journal.assert_clear()
                        driver = self.executor.interaction.estate_input()
                    else:
                        driver = LocalInput(self.executor.method)
                    if self.live:
                        if getattr(driver, 'is_child_session', False):
                            self.info_set('交互方式', '子会话 WGC / 子会话 agent 键鼠')
                            self.info_set('目标窗口', f'{driver.identity.title} {driver.size[0]}×{driver.size[1]}')
                            self.info_set('权限级别（子会话 agent）',
                                          '管理员' if driver.identity.elevated else '普通')
                        else:
                            self.info_set('交互方式', 'WGC / OK Pynput 前台')
                            self.info_set('权限级别（助手 / 目标）',
                                          f'{integrity(psutil.Process().pid)} / {integrity(driver.identity.pid)}')

                    cycle = run_estate_cycle(
                        self, flow, driver,
                        gateway=ActionGateway(self, journal), lease=lease,
                        live=self.live, scope=self.scope,
                        error_types=(RuntimeError, OSError, psutil.Error, pywintypes.error))
                    result = cycle.report
                finally:
                    if (driver and hasattr(driver, 'hwnd_window')
                            and driver in driver.hwnd_window.visible_monitors):
                        driver.hwnd_window.visible_monitors.remove(driver)
        except (RuntimeError, OSError, psutil.Error, pywintypes.error) as error:
            flow.notes.append(str(error))
            if getattr(driver, 'pending', None):
                flow.notes.append('未核实提交结果，停止领取。')
            self.log_info(str(error))
            result = flow.report(self.scope)
        self.info_set('任务结果', result)
        og.my_app.ready.emit(None, result)


class GameEstateTask(AutoEstateTask):
    scope = '游戏窗口'
    live = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动地产收益领取'
        self.description = '使用前台键鼠领取一次地产收益，确认领取状态后返回主界面。'
