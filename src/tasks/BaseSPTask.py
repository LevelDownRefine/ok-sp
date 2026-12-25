"""白银之城任务共用的页面判断。"""
import time

from ok import BaseTask

from src.daily_flow.modules.reward_ui import HOME, MENU
from src.resolution import normalize_frame


class BaseSPTask(BaseTask):
    _login_attempts = 0
    _login_retry_at = 0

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
        """等待大世界稳定出现。esc=False 时仍处理标题页。"""
        self._login_attempts = self._login_retry_at = 0
        if not self.wait_until(lambda: self.is_main(esc), time_out=time_out, settle_time=0.25):
            raise RuntimeError('等待回到大世界超时')

    def is_main(self, esc=True):
        """检查当前帧，允许返回时对主菜单和未识别页面限频按 Esc。"""
        frame = self.frame
        if frame is None:
            return False
        page = self.main_page(normalize_frame(frame))
        if page == HOME:
            self._login_attempts = self._login_retry_at = 0
            return True
        if page != MENU and self.check_login(frame):
            return False
        if esc:
            self.send_key('esc', interval=2)
        return False

    def check_login(self, frame=None):
        """识别并处理标题页。返回 True 表示本轮不要再按 Esc。"""
        from src import game_start, launcher
        from src.child_session_runtime import ChildSessionAdapter, TITLE_ENTRY_CENTER, _title_screen
        from src.daily_flow.frame_gate import FrameGate

        if time.monotonic() < self._login_retry_at:
            return True
        if frame is None:
            frame = self.frame
        if frame is None:
            return False
        gate = FrameGate()
        state, boxes = _title_screen(gate.accept(frame, self.executor), self)
        if state == 'title':
            point = TITLE_ENTRY_CENTER
        elif state == 'other':
            point = launcher._global_title_point(boxes)
        else:
            return False
        if not point:
            return False

        interaction = self.executor.interaction
        # 子会话的标题点击由 TitleEntry 统一计次，不在这里发宿主输入。
        if isinstance(interaction, ChildSessionAdapter) or self._login_attempts >= 2:
            return True
        window = interaction.capture.hwnd_window
        if not window.is_foreground():
            window.bring_to_front()
            self.sleep(2)
        driver = interaction.foreground_input()
        try:
            international = game_start._global_install(driver.identity.path)
            if international != (state == 'other'):
                return True
            if frame.shape[:2][::-1] != driver.size:
                raise RuntimeError("登录时客户区尺寸变化，取消点击")
            if launcher._click_title(self, driver, gate, point, international):
                self._login_attempts += 1
                self._login_retry_at = time.monotonic() + 10
        finally:
            driver.on_destroy()
        return True
