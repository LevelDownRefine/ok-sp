from contextlib import contextmanager

import cv2
import psutil
from ok import BaseTask, og
from ok.ui.qt.kit import icon

from src.daily_flow.actions import acquire_window_lease, check_task_runtime
from src.daily_flow.frame_gate import FrameGate
from src.daily_flow.journal import ActionJournal, NoPendingJournal
from src.daily_flow.modules import pc_ui, reward_ui
from src.estate import CITY, ESTATE, HOME, MENU, View
from src.estate_local import LocalInput, guard
from src.estate_live import integrity
from src.estate_reader import _income_flying
from src.estate_run import BONUS, ESC, INCOME, button


class AutoEstateTask(BaseTask):
    scope = '独立窗口'
    live = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '自动地产收益领取（独立窗口）'
        self.description = '从主界面自动导航、领取、确认状态并返回。仅操作本次创建的测试窗口。'

    def run(self):
        with self.estate_session():
            view, boxes = self.enter_estate()
            if view.milestone_ready:
                view, boxes = self.claim(BONUS, boxes, lambda v: v.milestone_ready is False)
            elif view.milestone_ready is None:
                self._notes.append('里程碑状态不明，跳过。')

            if view.available:
                self.claim(INCOME, boxes, lambda v: not v.available)
            else:
                self._notes.append('普通收益冷却中，跳过。')
            self.ensure_home()

    def enter_estate(self):
        view, boxes = self.wait_page(HOME, MENU)
        if view.page == HOME:
            self._driver.send(ESC, ())
            _, boxes = self.wait_page(MENU)
        self._driver.send(CITY, boxes)
        _, boxes = self.wait_page(CITY)
        self._driver.send('地产', boxes)
        return self.wait_page(ESTATE, timeout=25)

    def ensure_home(self):
        for page in (CITY, MENU, HOME):
            self._driver.send(ESC, ())
            self.wait_page(page)

    def claim(self, action, boxes, confirmed):
        self._journal.assert_clear()
        self._driver.send(action, boxes)
        result = self.wait_page(ESTATE, check=confirmed)
        self._driver.confirmed(action)
        self._notes.append(f'{action}已确认。')
        return result

    def wait_page(self, *pages, check=None, timeout=10):
        """只在等待时取帧，直接使用命中帧的按钮。"""
        driver = self._driver

        def match():
            if self.live:
                driver.check()
            else:
                guard(driver.target)
            window = self.executor.method.hwnd_window
            if window is not driver.hwnd_window or window.hwnd != driver.target:
                raise RuntimeError('窗口绑定发生变化。')
            size = driver.size if self.live else (1920, 1080)
            image = self._gate.accept(self.frame, self.executor, client_size=size)
            view, boxes = self._identify(image)
            if view.page in pages and (check is None or check(view)):
                return view, boxes

        result = self.wait_until(match, time_out=timeout, settle_time=0, post_action=lambda: self.sleep(.15))
        if not result:
            raise RuntimeError('领取结果不明，停止操作。' if check else f'未确认{"或".join(pages)}，停止操作。')
        check_task_runtime(self)
        return result

    def _identify(self, image):
        """模板文件名提供参考位置，所有匹配都使用同一帧。"""
        def hit(name, vertical=.02):
            matches = self.find_feature('sp_auto_estate_' + name, frame=image, threshold=.92,
                                        horizontal_variance=.02, vertical_variance=vertical, limit=2)
            if len(matches) > 1:
                raise RuntimeError(f'地产模板 {name} 匹配不唯一。')
            return matches[0] if matches else None

        # 复用 PC 界面的主界面判定，task=None 关闭 OCR 回退。
        pc = pc_ui.read_pc(image, None, self.executor.feature_set, mode='mail')
        if pc.page not in (pc_ui.HOME, pc_ui.MENU, reward_ui.UNKNOWN):
            return View(), []
        home = pc.page == pc_ui.HOME
        menu, city, title = hit('menu'), hit('city_entry'), hit('title')
        if sum((home, menu is not None, city is not None, title is not None)) != 1:
            return View(), []
        if home:
            return View(HOME), []
        if menu:
            return View(MENU), [menu.copy(name=CITY)]
        if city:
            return View(CITY), [city.copy(name='地产', y_offset=.046*image.shape[0])]

        # 只接受可领和冷却图标恰好命中一个的画面，排除暗场和收益动画。
        w = image.shape[1]
        if (image[42:88, 107:227].min(axis=2) > 214).sum() < 60:
            return View(), []
        ready, cooldown = hit('ready'), hit('cooldown')
        if (ready is None) == (cooldown is None) or _income_flying(image, ready is not None):
            return View(), []
        boxes = [ready.copy(name=INCOME, x_offset=.04*w)] if ready else []
        reward = hit('reward', vertical=.10)
        if reward:
            boxes.append(reward.copy(name=BONUS, x_offset=.038*w))
        point = button(BONUS, boxes)
        bonus = self._milestone_ready(image, point[1]) if point else None
        return View(ESTATE, available=ready is not None, milestone_ready=bonus), boxes

    @staticmethod
    def _milestone_ready(image, y):
        """只看奖励行的红点和金色高亮，两者不一致时跳过。"""
        dots = cv2.countNonZero(cv2.inRange(image[y-15:y+15, 177:221], (0, 0, 175), (100, 110, 255)))
        band = image[y+14:y+31, 78:335].astype('int16')
        gold = ((band[:, :, 2] > 130) & (band[:, :, 2] - band[:, :, 0] > 23)).mean()
        if dots > 60 and gold > .06:
            return True
        if dots < 6 and gold < .03:
            return False
        return None

    @contextmanager
    def estate_session(self):
        """在窗口锁内绑定本轮输入，退出时移除监听器，未确认的领取保留记录。"""
        with acquire_window_lease():
            journal = ActionJournal() if self.live else NoPendingJournal()
            journal.assert_clear()
            driver = self.executor.interaction.estate_input() if self.live else LocalInput(self.executor.method)
            try:
                self._driver, self._journal = driver, journal
                self._gate = FrameGate()
                self._notes = ['城市地产 · ' + self.scope]
                if self.live:
                    self._show_window()
                yield
            finally:
                monitors = driver.hwnd_window.visible_monitors
                if driver in monitors:
                    monitors.remove(driver)
                self._driver = self._journal = self._gate = None
                if getattr(driver, 'pending', None):
                    self.info_set('任务结果', '未核实提交结果，停止领取。')

        result = '\n'.join([*self._notes, '已返回主界面'])
        self.info_set('任务结果', result)
        og.my_app.ready.emit(None, result)

    def _show_window(self):
        driver = self._driver
        if getattr(driver, 'is_child_session', False):
            self.info_set('交互方式', '子会话 WGC / 子会话 agent 键鼠')
            self.info_set('目标窗口', f'{driver.identity.title} {driver.size[0]}×{driver.size[1]}')
            self.info_set('权限级别（子会话 agent）', '管理员' if driver.identity.elevated else '普通')
        else:
            self.info_set('交互方式', 'WGC / OK Pynput 前台')
            self.info_set('权限级别（助手 / 目标）',
                          f'{integrity(psutil.Process().pid)} / {integrity(driver.identity.pid)}')


# 自 #142 起不再注册为手动任务：地产收益由一键日常的城市地产模块领取，旧计划任务的编号和名称在 main 中拒绝启动。
class GameEstateTask(AutoEstateTask):
    scope = '游戏窗口'
    live = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动地产收益领取'
        self.description = '使用前台键鼠领取一次地产收益，确认领取状态后返回主界面。'
