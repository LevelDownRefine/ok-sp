"""地产专用：目标按钮解析、旧提交记录和回执。"""
import os
import time

import win32gui

from src.estate_live import LiveInput, LOCK
from src.estate_run import BONUS, ESC, INCOME, button


class EstateInput(LiveInput):
    def send(self, action, boxes):
        self.check()
        self.point = None
        if action == ESC:
            self.send_key('esc', down_time=.06)
            return
        point = button(action, boxes)
        if point is None:
            raise RuntimeError('缺少唯一的目标按钮，未点击。')
        x, y = point
        w, h = self.size
        client = round(x*w/1920), round(y*h/1080)
        pos = win32gui.ClientToScreen(self.target, client)
        if (tuple(self.capture.get_abs_cords(*client)) != pos
                or win32gui.WindowFromPoint(pos) != self.target):
            raise RuntimeError('客户区坐标不一致或按钮被遮挡，未点击。')
        self.move(*client)
        self.point = client
        time.sleep(.09)
        self.clickable()
        if action in (BONUS, INCOME):
            # 必须先取得独占记录。中断、超时、输入失败或异常退出均保留待核验状态。
            LOCK.parent.mkdir(exist_ok=True)
            with LOCK.open('x', encoding='utf8') as f:
                self.pending = action
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + action)
                f.flush()
                os.fsync(f.fileno())
        self.click(name=action, down_time=.06)

    def confirmed(self, action):
        if self.pending != action:
            raise RuntimeError('提交与回执不匹配。')
        LOCK.unlink()
        self.pending = None
