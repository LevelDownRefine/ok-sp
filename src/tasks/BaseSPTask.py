"""白银之城任务共用的页面判断。"""
from ok import BaseTask

from src.daily_flow.modules.reward_ui import HOME, MENU


class BaseSPTask(BaseTask):
    def main_page(self, frame=None, mode='roam'):
        """默认读取框架当前帧。仅返回大世界或主菜单，无法确认时返回 None。"""
        from src.daily_flow.modules import pc_ui

        if frame is None:
            frame = self.frame
        if frame is None:
            return None
        page = pc_ui.read_pc(frame, self, self.executor.feature_set, mode).page
        return page if page in (HOME, MENU) else None

    def in_world(self, frame=None, mode='roam'):
        """判断当前帧是否在大世界。"""
        return self.main_page(frame, mode) == HOME

    def in_menu(self, frame=None, mode='roam'):
        """判断当前帧是否在主菜单第一页。"""
        return self.main_page(frame, mode) == MENU

    def ensure_main(self, esc=True, time_out=30):
        """等待大世界稳定出现。esc=False 时只等待，不发送返回键。"""
        if not self.wait_until(lambda: self.is_main(esc), time_out=time_out, settle_time=0.25):
            raise RuntimeError('等待回到大世界超时')

    def is_main(self, esc=True):
        """检查当前帧，允许返回时对主菜单和未识别页面限频按 Esc。"""
        frame = self.frame
        if frame is None:
            return False
        if self.in_world(frame):
            return True
        if esc:
            self.send_key('esc', interval=2)
        return False
