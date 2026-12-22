import cv2
import psutil
import pywintypes
from ok import BaseTask, og
from ok.feature.FeatureSet import TemplateFormatError
from ok.ui.qt.kit import icon

from src.daily_flow.actions import ActionGateway, acquire_window_lease
from src.daily_flow.contracts import ActionPlan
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
        self._driver = None
        self._gate = FrameGate()
        self._notes = ['城市地产 · ' + self.scope]
        try:
            with acquire_window_lease() as self._lease:
                journal = ActionJournal() if self.live else NoPendingJournal()
                journal.assert_clear()
                self._gateway = ActionGateway(self, journal)
                self._driver = (self.executor.interaction.estate_input() if self.live
                                else LocalInput(self.executor.method))
                try:
                    if self.live:
                        self._show_window()
                    self.collect_estate()
                    self._notes.append('已返回主界面')
                finally:
                    monitors = self._driver.hwnd_window.visible_monitors
                    if self._driver in monitors:
                        monitors.remove(self._driver)
        except (RuntimeError, OSError, psutil.Error, pywintypes.error, cv2.error, TemplateFormatError) as error:
            self._notes.append(str(error))
            if getattr(self._driver, 'pending', None):
                self._notes.append('未核实提交结果，停止领取。')
            self.log_info(str(error))
        finally:
            self._driver = self._gate = self._gateway = self._lease = None
        result = '\n'.join(self._notes)
        self.info_set('任务结果', result)
        og.my_app.ready.emit(None, result)

    def collect_estate(self):
        """从大世界或已打开的主菜单开始，每次只发一个动作。"""
        start = self.wait_page(HOME, MENU)
        estate = self.enter_estate(start)
        estate = self.collect_milestone(estate)
        estate = self.collect_income(estate)
        self.ensure_home(estate)

    def enter_estate(self, view):
        if view.page == HOME:
            self._send(ESC, view)
            view = self.wait_page(MENU)
        self._send(CITY, view)
        city = self.wait_page(CITY)
        self._send('地产', city)
        return self.wait_page(ESTATE, timeout=25)

    def collect_milestone(self, view):
        if view.milestone_ready:
            return self._claim(BONUS, view, lambda v: v.milestone_ready is False)
        if view.milestone_ready is None:
            self._notes.append('里程碑状态不明，跳过。')
        return view

    def collect_income(self, view):
        if view.available:
            return self._claim(INCOME, view, lambda v: not v.available)
        self._notes.append('普通收益冷却中，跳过。')
        return view

    def ensure_home(self, view):
        for page in (CITY, MENU, HOME):
            self._send(ESC, view)
            view = self.wait_page(page)

    def _claim(self, action, view, confirmed):
        self._send(action, view)
        after = self.wait_page(ESTATE, check=confirmed)
        self._driver.confirmed(action)
        self._notes.append(f'{action}已确认。')
        return after

    def wait_page(self, *pages, check=None, timeout=10):
        """连续两帧确认页面和领取状态。等待期间只读画面。"""
        previous = None

        def stable():
            nonlocal previous
            view, _ = self._read(self.frame)
            same = view == previous
            previous = view
            if same and view.page in pages and (check is None or check(view)):
                return view

        view = self.wait_until(stable, time_out=timeout, settle_time=0, post_action=lambda: self.sleep(.15))
        if not view:
            raise RuntimeError('领取结果不明，停止操作。' if check else f'未确认{"或".join(pages)}，停止操作。')
        return view

    def _send(self, action, view):
        def valid(current, boxes):
            return current == view and (action == ESC or button(action, boxes) is not None)

        claim = action in (BONUS, INCOME)
        plan = ActionPlan('estate', f'{view.page}-{action}', view.page, action,
                          '确认领取状态' if claim else '确认切页', mutating=claim)
        self._gateway.dispatch(plan, self._lease, driver=self._driver,
                               observe_fresh=lambda: self._read(self.next_frame()),
                               target_ok=valid, driver_managed_pending=True)
        self.sleep(.15 if claim else .4)

    def _read(self, frame):
        driver = self._driver
        if self.live:
            driver.check()
        else:
            guard(driver.target)
        image = self._gate.accept(frame, self.executor, client_size=driver.size if self.live else (1920, 1080))
        if (image.shape[:2] != (1080, 1920) or self.executor.method.hwnd_window is not driver.hwnd_window
                or driver.hwnd_window.hwnd != driver.target):
            raise RuntimeError('截图或绑定发生变化。')
        return self._identify(image)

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
        bonus = None
        reward = hit('reward', vertical=.10)
        if reward:
            boxes.append(reward.copy(name=BONUS, x_offset=.038*w))
        if reward and button(BONUS, boxes):
            y = round(reward.y + reward.height/2)
            # 只判断奖励行的红点和金色高亮，忽略计划阶段旁的红点。
            dots = cv2.countNonZero(cv2.inRange(image[y-15:y+15, 177:221], (0, 0, 175), (100, 110, 255)))
            band = image[y+14:y+31, 78:335].astype('int16')
            gold = ((band[:, :, 2] > 130) & (band[:, :, 2] - band[:, :, 0] > 23)).mean()
            if dots > 60 and gold > .06:
                bonus = True
            elif dots < 6 and gold < .03:
                bonus = False
        return View(ESTATE, available=ready is not None, milestone_ready=bonus), boxes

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


class GameEstateTask(AutoEstateTask):
    scope = '游戏窗口'
    live = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动地产收益领取'
        self.description = '使用前台键鼠领取一次地产收益，确认领取状态后返回主界面。'
