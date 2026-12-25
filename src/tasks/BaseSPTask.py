"""白银之城任务共用的页面判断。"""
from ok import BaseTask

from src.daily_flow.modules import pc_ui
from src.daily_flow.modules.reward_ui import HOME, MENU


class BaseSPTask(BaseTask):
    def main_page(self, frame, mode='roam'):
        """识别一帧中的大世界或主菜单。转场、遮挡及其他页面返回 None。"""
        page = pc_ui.read_pc(frame, self, self.executor.feature_set, mode).page
        return page if page in (HOME, MENU) else None

    def in_world(self, frame, mode='roam'):
        """判断当前帧是否在大世界。"""
        return self.main_page(frame, mode) == HOME

    def in_menu(self, frame, mode='roam'):
        """判断当前帧是否在主菜单第一页。"""
        return self.main_page(frame, mode) == MENU
