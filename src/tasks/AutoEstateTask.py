from time import monotonic

from ok import BaseTask, og
from ok.ui.qt.kit import icon
import psutil
import pywintypes

from src.estate import ESTATE, pair
from src.estate_local import LocalInput, guard
from src.estate_live import integrity
from src.estate_run import EstateRun, ESC, button
from src.tasks.EstateTask import read_estate


class AutoEstateTask(BaseTask):
    scope = '独立窗口'
    live = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动地产收益领取（独立窗口）'
        self.description = '从主界面自动导航、领取、核账并返回。仅操作本次创建的测试窗口。'

    def run(self):
        flow = EstateRun(monotonic(), stop_uncertain=self.live)
        driver = None
        try:
            if self.live:
                driver = self.executor.interaction.estate_input()
            else:
                driver = LocalInput(self.executor.method)
            if self.live:
                self.info_set('交互方式', 'WGC / OK Pynput 前台')
                self.info_set('权限级别（助手 / 目标）', f'{integrity(psutil.Process().pid)} / {integrity(driver.identity.pid)}')
            def next_image():
                if self.live:
                    driver.check()
                else:
                    guard(driver.target)
                frame = self.next_frame()
                size = driver.size if self.live else (1920, 1080)
                if (frame is None or frame.shape[:2] != size[::-1]
                        or self.executor.method.hwnd_window is not driver.hwnd_window
                        or driver.hwnd_window.hwnd != driver.target):
                    raise RuntimeError('截图或绑定发生变化。')
                return read_estate(self, frame, .75)

            while not flow.finished:
                view, boxes, _ = next_image()
                self.info_set('识别页面', view.page)
                if view.page == ESTATE:
                    self.info_set('普通收益', pair(view.amount))
                    self.info_set('余额', pair(view.balance))
                    self.info_set('里程碑可领', str(view.milestone_ready))
                    self.info_set('冷却秒数', str(view.cooldown))
                pending = flow.pending
                action = flow.tick(view, monotonic())
                if pending and pending != flow.pending:
                    driver.confirmed(pending)
                    self.info_set('到账核验', pending)
                if action:
                    if self.live and action != ESC:
                        # 点击前另取一帧，避免页面移动后用上一次 OCR 的坐标。
                        current, fresh, _ = next_image()
                        if (current != view or not button(action, fresh)
                                or monotonic() > flow.deadline):
                            raise RuntimeError('点击前页面或目标变化，本次未点击。')
                        boxes = fresh
                    driver.send(action, boxes)
                    self.info_set('本次操作', action)
                if not flow.finished:
                    self.sleep(.15)
        except (RuntimeError, OSError, psutil.Error, pywintypes.error) as error:
            flow.notes.append(str(error))
            if getattr(driver, 'pending', None):
                flow.notes.append('未核实提交结果，停止领取。')
            self.log_info(str(error))
        finally:
            if driver and driver in driver.hwnd_window.visible_monitors:
                driver.hwnd_window.visible_monitors.remove(driver)
        result = flow.report(self.scope)
        self.info_set('任务结果', result)
        og.my_app.ready.emit(None, result)


class GameEstateTask(AutoEstateTask):
    scope = '游戏窗口'
    live = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动地产收益领取'
        self.description = '仅限获授权窗口，存在封号风险。点击运行后占用前台键鼠，领取一次、核账并返回主界面。'
