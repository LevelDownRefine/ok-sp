"""常驻取帧任务：让 executor 持续取帧，使框架 blur_area 的模糊叠加保持刷新。

ok-script 的模糊叠加只在 executor.next_frame() 时生成补丁；本任务只取帧、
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
        self.next_frame()
        return False  # 保持轮转，不结束