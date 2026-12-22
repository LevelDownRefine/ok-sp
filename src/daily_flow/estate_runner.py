"""一键日常与独立任务共用的顺序地产流程。"""
from dataclasses import dataclass
from time import monotonic

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import ActionPlan
from src.daily_flow.frame_gate import FrameGate
from src.resolution import supported_size
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN
from src.estate_run import (
    BONUS, ESC, INCOME, PARTIAL, NEXT_PAGE, PAGE_CONFIRMED, TAKEOVER, button, rejection,
)


@dataclass
class EstateCycleResult:
    report: str
    home: bool
    pending: str | None
    actions: int
    mutating_actions: int
    verified_actions: int
    incomplete_evidence: bool = False
    skipped_cooldown: bool = False
    locked_actions: tuple[str, ...] = ()
    error: str = ''
    notes: tuple[str, ...] = ()


def estate_error_types() -> tuple[type[BaseException], ...]:
    try:
        import psutil
        import pywintypes
    except ImportError:
        return (RuntimeError, OSError)
    return (RuntimeError, OSError, psutil.Error, pywintypes.error)


def read_estate(task, frame):
    from src.estate_reader import inspect
    return inspect(frame, task.executor.feature_set)


def cooling(view):
    return view.cooldown_visible or view.cooldown is not None


class EstateRunner:
    """只在等待返回后操作，wait_until 回调不发送输入。"""

    def __init__(self, task, flow, driver, read_page, gateway, lease, live, allowed):
        self.task, self.flow, self.driver = task, flow, driver
        self.read_page = read_page or self.read_window
        self.gateway, self.lease = gateway, lease
        self.live, self.allowed = live, allowed
        self.actions = self.claims = self.verified = 0
        self.locked = []
        self.gate = FrameGate()

    def run(self):
        if self.flow.return_only:
            return self.ensure_home(self.wait_page(HOME, MENU, CITY, ESTATE))
        start = self.wait_page(HOME, MENU, timeout=30, start=True)
        estate = self.enter_estate(start)
        if not self.flow.incomplete_evidence:
            estate = self.collect_milestone(estate)
            estate = self.collect_income(estate)
        self.ensure_home(estate)

    def enter_estate(self, start):
        if start.page == HOME:
            self.send(ESC, start)
            start = self.wait_page(MENU)
        self.send(CITY, start)
        city = self.wait_page(CITY)
        self.send('地产', city)
        view = self.wait_page(ESTATE, timeout=25)
        if view.page != ESTATE or view == PARTIAL:
            self.flow.incomplete_evidence = True
            reason = '读数不全' if view.page == ESTATE else '页面未切换'
            self.flow.notes.append(f'{reason}（{self.flow.diagnostic}），未领取。')
        return view

    def ensure_home(self, current):
        self.flow.return_only = True
        while current.page != HOME:
            destination = NEXT_PAGE[current.page]
            self.send(ESC, current)
            current = self.wait_page(destination)
        self.flow.home = True

    def collect_milestone(self, view):
        if view.milestone_ready is None:
            self.flow.incomplete_evidence = True
            self.flow.notes.append('里程碑证据不足，跳过。')
        elif view.milestone_ready:
            if self.allowed is None or BONUS in self.allowed:
                return self.claim(BONUS, view, lambda v: v.milestone_ready is False)
            self.locked.append(BONUS)
            self.flow.notes.append('里程碑操作已锁定。')
        return view

    def collect_income(self, view):
        if cooling(view):
            self.flow.skipped_cooldown = True
            self.flow.notes.append('普通收益冷却中，跳过。')
        elif view.available:
            return self.claim(INCOME, view, cooling)
        else:
            self.flow.incomplete_evidence = True
        return view

    def claim(self, action, before, confirmed):
        self.send(action, before)
        after = self.wait_page(ESTATE, check=confirmed)
        self.driver.confirmed(action)
        self.verified += 1
        self.flow.notes.append(f'{action}已确认。')
        return after

    def read_window(self, frame):
        if self.live:
            self.driver.check()
        else:
            from src.estate_local import guard
            guard(self.driver.target)
        size = self.driver.size if self.live else (1920, 1080)
        frame = self.gate.accept(frame, self.task.executor, client_size=size)
        window = self.driver.hwnd_window
        if (frame.shape[:2] != (1080, 1920) or not supported_size(size)
                or self.task.executor.method.hwnd_window is not window
                or window.hwnd != self.driver.target):
            raise RuntimeError('截图或绑定发生变化。')
        return read_estate(self.task, frame)

    def read(self, frame):
        self.lease.assert_valid()
        check_task_runtime(self.task)
        if self.gateway.expired():
            raise RuntimeError('超过总超时，未发送输入。')
        view, boxes, logs = self.read_page(frame)
        check_task_runtime(self.task)
        reason = rejection(logs) if view.page == UNKNOWN else None
        if reason in PAGE_CONFIRMED:
            view = PARTIAL
        self.boxes = boxes
        return view, reason

    def wait_page(self, *pages, timeout=10, start=False, check=None):
        """连续两帧确认页面。领取只等待状态变化，不重发点击。"""
        previous = None
        started = monotonic()
        stable = None
        count = 0

        def sample():
            nonlocal count, stable, previous
            view, reason = self.read(self.task.frame)
            now = monotonic()
            count += 1
            if reason:
                self.flow.diagnostic = f'最后拒绝：{reason}'
            stable = view.page if view == previous else None
            previous = view
            if start and view.page == MENU and button(CITY, self.boxes) is None:
                previous = None
            elif stable in pages:
                if check:
                    if view != PARTIAL and check(view):
                        return True
                elif view != PARTIAL or now - started >= 4 or self.flow.return_only:
                    return True
            if start and count >= 8:
                raise RuntimeError('未确认主界面或主菜单，未发送输入。')
            return now - started >= timeout

        found = self.task.wait_until(sample, time_out=timeout, settle_time=0,
                                     post_action=lambda: self.task.sleep(.15))
        if found and monotonic() - started < timeout:
            return previous
        if start:
            raise RuntimeError('未确认主界面或主菜单，未发送输入。')
        if check:
            raise RuntimeError('领取结果不明，停止领取，不再提交。')
        if pages == (ESTATE,) and stable in (CITY, MENU, HOME):
            return previous
        raise PageTimeout(f'未确认{pages[0]}（{self.flow.diagnostic}），已停止输入。{TAKEOVER}')

    def send(self, action, view):
        if self.allowed is not None and action not in self.allowed:
            raise RuntimeError(f'未授权操作 {action}。')
        mutating = action in (BONUS, INCOME)
        started = monotonic()

        def fresh():
            if not self.live:
                return view, self.boxes
            current, reason = self.read(self.task.next_frame())
            if reason:
                self.flow.diagnostic = f'发送前复核最后拒绝：{reason}'
            if monotonic() - started >= 10:
                raise RuntimeError('点击前复读超时，本次未发送。')
            if action == ESC:
                if current.page != view.page:
                    raise RuntimeError('返回前页面变化，本次未发送。')
            elif current != view:
                raise RuntimeError('点击前页面或目标变化，本次未点击。')
            return current, self.boxes

        def valid(current, boxes):
            return current.page == view.page and (action == ESC or button(action, boxes) is not None)

        plan = ActionPlan('estate', f'estate-{self.actions+1}-{action}', view.page, action,
                          '等待新画面核验' if mutating else '等待新页面稳定', timeout=10, mutating=mutating)
        self.gateway.dispatch(plan, self.lease, driver=self.driver, observe_fresh=fresh,
                              target_ok=valid, driver_managed_pending=True)
        self.actions += 1
        self.claims += int(mutating)
        self.task.info_set('本次操作', action)
        self.task.sleep(.15 if mutating else .4)


class PageTimeout(RuntimeError):
    """无法确认安全页面，停止输入。"""


def run_estate_cycle(task, flow, driver, read_page=None, *, gateway, lease, live, scope,
                     allowed_actions=None, error_types=(RuntimeError, OSError)):
    runner = EstateRunner(task, flow, driver, read_page, gateway, lease, live, allowed_actions)
    error = ''
    try:
        runner.run()
    except PageTimeout as exc:
        flow.notes.append(str(exc))
    except error_types as exc:
        error = str(exc)
        flow.notes.append(error)
        task.log_info(error)
    report = flow.report(scope)
    task.info_set('任务结果', report)
    pending = getattr(driver, 'pending', None)
    if runner.claims > runner.verified and not pending:
        pending = '结果不明'
    return EstateCycleResult(report, flow.home, pending, runner.actions, runner.claims, runner.verified,
                             flow.incomplete_evidence, flow.skipped_cooldown, tuple(runner.locked),
                             error, tuple(flow.notes))
