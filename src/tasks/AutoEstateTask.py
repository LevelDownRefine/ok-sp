from time import monotonic

from ok import BaseTask, og
from ok.ui.qt.kit import icon

from src.estate import ESTATE, pair
from src.estate_local import LocalInput, guard
from src.estate_run import EstateRun
from src.tasks.EstateTask import read_estate


class AutoEstateTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动地产收益领取（独立窗口）'
        self.description = '从主界面自动导航、领取、核账并返回。仅操作本次创建的测试窗口。'

    def run(self):
        flow = EstateRun(monotonic())
        try:
            driver = LocalInput(self.executor.method)
            while not flow.finished:
                guard(driver.target)
                frame = self.next_frame()
                if (frame is None or frame.shape[:2] != (1080, 1920)
                        or self.executor.method.hwnd_window.hwnd != driver.target):
                    raise RuntimeError('截图或绑定发生变化。')
                view, boxes, _ = read_estate(self, frame, .75)
                self.info_set('识别页面', view.page)
                if view.page == ESTATE:
                    self.info_set('普通收益', pair(view.amount))
                    self.info_set('余额', pair(view.balance))
                pending = flow.pending
                action = flow.tick(view, monotonic())
                if pending and pending != flow.pending:
                    driver.confirmed(pending)
                if action:
                    driver.send(action, boxes)
                    self.info_set('本次操作', action)
                if not flow.finished:
                    self.sleep(.15)
        except (RuntimeError, OSError) as error:
            flow.notes.append(str(error))
            if flow.pending:
                flow.notes.append('未核实提交结果，停止领取。')
            self.log_error(str(error))
        self.info_set('任务结果', flow.report())
        og.my_app.ready.emit(None, flow.report())
