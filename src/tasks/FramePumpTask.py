"""常驻取帧任务：让 executor 持续取帧，使框架 blur_area 的模糊叠加保持刷新。

ok-script 的 blur 叠加依赖 executor 取帧来刷新；本任务持续取帧、
不识别、不输入，默认启用但不在任务列表显示，避免打扰用户。
"""
from ok import TriggerTask


class FramePumpTask(TriggerTask):
    requires_foreground = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '模糊保持'
        self.description = '持续取帧以刷新 UID 模糊叠加（无识别、无输入）。'
        self.trigger_interval = 0
        self.visible = False
        self.default_config['_enabled'] = True

    def run(self):
        self.next_frame()  # 驱动 executor 取帧，刷新 blur overlay
        return False  # 保持轮转，不结束
