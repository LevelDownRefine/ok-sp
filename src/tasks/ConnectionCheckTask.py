"""连接自检（只读，#67）：在 OK 已连接时补测取帧和尺寸一致性，不发送任何输入。"""
from ok import BaseTask, og
from ok.task.exceptions import FinishedException, TaskDisabledException
from ok.ui.qt.kit import icon

from src.connection_check import run_check


class ConnectionCheckTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '连接自检（只读）'
        self.description = '检查游戏窗口、权限、取帧、尺寸和识别模板，给出处理建议。不发送键鼠，不切换窗口。'

    def run(self):
        method = getattr(self.executor, 'method', None)
        method = type(method).__name__ if method is not None else None
        # 先在任务线程取帧：停止任务或退出程序的异常照常抛出，其余截图错误只记为「截图出错」。
        try:
            frame = self.next_frame()
        except (TaskDisabledException, FinishedException):
            raise
        except Exception:  # noqa: BLE001
            result = ('error', method, None)
        else:
            if frame is None or not getattr(frame, 'size', 0):
                result = ('empty', method, None)
            else:
                h, w = frame.shape[:2]
                result = ('ok', method, (int(w), int(h)))
        report, body, brief = run_check(frame_probe=lambda: result)
        self.info_set('异常项', len(report.failures))
        og.my_app.ready.emit(None, body + '\n\n可复制摘要：\n' + brief)
        self.log_info(f'连接自检完成：{report.overall}')
