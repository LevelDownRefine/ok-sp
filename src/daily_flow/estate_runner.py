"""一键日常与独立任务共用的顺序地产流程。"""
from dataclasses import dataclass, replace
from time import monotonic

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import ActionPlan
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN, EstateSession, clock, pair
from src.estate_run import (
    BONUS, ESC, INCOME, PARTIAL, ENTRY_SECONDS, ENTRY_TOTAL, NEXT_PAGE, PAGE_CONFIRMED,
    PARTIAL_FRAMES, PARTIAL_SECONDS, STOP_REASONS, TAKEOVER, button, receipt, rejection,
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


class EstateRunner:
    """只在等待返回后操作，wait_until 回调不发送输入。"""

    def __init__(self, task, flow, driver, read_page, gateway, lease, live, allowed):
        self.task, self.flow, self.driver = task, flow, driver
        self.read_page, self.gateway, self.lease = read_page, gateway, lease
        self.live, self.allowed = live, allowed
        self.actions = self.claims = self.verified = 0
        self.locked = []

    def run(self):
        if self.flow.return_only:
            return self.ensure_home(self.wait_page(HOME, MENU, CITY, ESTATE))
        start = self.wait_start()
        estate = self.enter_estate(start)
        if estate.page == ESTATE and estate != PARTIAL:
            estate = self.collect_income(estate)
        self.ensure_home(estate)

    def enter_estate(self, start):
        if start.page == HOME:
            self.send(ESC, start)
            start = self.wait_page(MENU)
        self.send(CITY, start)
        city = self.wait_page(CITY)
        self.send('地产', city)
        return self.wait_page(ESTATE, entry=True)

    def ensure_home(self, current):
        self.flow.return_only = True
        while current.page != HOME:
            destination = NEXT_PAGE[current.page]
            self.send(ESC, current)
            current = self.wait_page(destination)
        self.flow.home = True

    def collect_income(self, view):
        if view.milestone_ready and self.allowed is not None and BONUS not in self.allowed:
            self.locked.append(BONUS)
            self.flow.notes.append('里程碑操作未纳入统一入口证据范围，已锁定。')
            view = replace(view, milestone_ready=False)
        elif view.milestone_ready is False:
            self.flow.notes.append('里程碑未亮，跳过。')
        elif view.milestone_ready is None:
            self.flow.incomplete_evidence = True
            self.flow.notes.append('里程碑证据不足，跳过。')

        for action in (BONUS, INCOME):
            if action == BONUS and not view.milestone_ready:
                continue
            if action == INCOME and view.cooldown is not None:
                self.flow.skipped_cooldown = True
                self.flow.notes.append(f'普通收益冷却 {clock(view.cooldown)}，直接跳过。')
                break
            if ((view.cooldown is None and not view.ready) or view.stage is None
                    or None in view.balance + view.amount + view.rate):
                self.flow.incomplete_evidence = True
                self.flow.notes.append('收益或基线不完整，未提交。')
                break
            self.send(action, view)
            view = self.wait_receipt(action, view)
            self.driver.confirmed(action)
            self.verified += 1
            self.task.info_set('到账核验', action)
        return view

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

    def wait_start(self):
        session = EstateSession()
        pages = (HOME, MENU)
        count = 0
        gap = '起始页未知'

        def sample():
            nonlocal count, gap
            view, _ = self.read(self.task.frame)
            count += 1
            previous = session.last
            stable = session.feed(view, monotonic()).page
            if view.page == MENU and button(CITY, self.boxes) is None:
                session.last = None
                gap = '主菜单未读到唯一城中动向入口'
            elif stable in pages:
                return True
            elif view.page == UNKNOWN:
                gap = '起始页未知'
            elif view.page not in pages:
                gap = f'当前为{view.page}，不是主界面或主菜单'
            else:
                gap = '主界面与主菜单切换中' if previous and previous.page in pages else '仅一帧确认起始页'
            if count >= 8:
                raise RuntimeError(f'未确认稳定起点（{gap}；读取 {count} 帧，只读复核 3 轮），未发送输入。')

        if self.wait_until(sample, 30):
            return session.last
        raise RuntimeError(f'未确认稳定起点（{gap}；读取 {count} 帧），未发送输入。')

    def wait_until(self, sample, seconds):
        return self.task.wait_until(sample, time_out=seconds, settle_time=0,
                                    post_action=lambda: self.task.sleep(.15))

    def wait_receipt(self, action, before):
        session = EstateSession()
        settled = None

        def confirmed():
            nonlocal settled
            view, _ = self.read(self.task.frame)
            now = monotonic()
            elapsed = now - self.sent_at
            if elapsed >= 10:
                raise RuntimeError(action + '结果不明，停止领取，不再提交。')
            previous, previous_time = session.last, session.last_time
            stable = session.feed(view, now).page
            if action == INCOME and view.amount == (0, 0) and view.cooldown and settled is None:
                settled = elapsed
            if action == INCOME and self.flow.income_status_only:
                if not (previous and all(v.page == ESTATE and v.stage == before.stage and not v.available
                                         and v.amount == (0, 0) and v.cooldown for v in (previous, view))
                        and 0 <= previous.cooldown - view.cooldown <= now - previous_time + 1.5):
                    return False
            elif stable != ESTATE:
                return False
            note = receipt(action, before, view, previous, settled,
                           status_only=self.flow.income_status_only,
                           allow_accrual=self.flow.allow_accrual)
            if note:
                self.flow.notes.append(note)
                return True

        if self.wait_until(confirmed, 10):
            return session.last
        raise RuntimeError(action + '结果不明，停止领取，不再提交。')

    def wait_page(self, *pages, entry=False):
        """用连续新帧确认目标。"""
        session = EstateSession()
        started = self.sent_at if entry else monotonic()
        budget = ENTRY_TOTAL if entry else 10
        stage = '入页确认' if entry else '返回' if self.flow.return_only else '导航'
        rejected = same = partial = 0
        last_reason = partial_since = None
        result = None

        def sample():
            nonlocal rejected, same, partial, last_reason, partial_since, result
            view, reason = self.read(self.task.frame)
            now = monotonic()
            elapsed = now - started
            self.task.info_set('识别页面', view.page)
            if view.page == UNKNOWN or view == PARTIAL:
                rejected += 1
                same = same + 1 if last_reason == reason else 1
                last_reason = reason
                self.flow.diagnostic = (f'{stage}最后拒绝：{reason or "未分类"}，同类连续 {same} 帧，'
                                        f'未确认连续 {rejected} 帧，累计 {elapsed:.1f} 秒')
            else:
                rejected = same = 0
            if view.page == ESTATE:
                for key, value in (('普通收益', pair(view.amount)), ('余额', pair(view.balance)),
                                   ('里程碑可领', str(view.milestone_ready)), ('冷却秒数', str(view.cooldown))):
                    self.task.info_set(key, '读数不全' if view == PARTIAL else value)

            stable = session.feed(view, now).page
            if entry:
                if stable == ESTATE and view == PARTIAL:
                    partial += 1
                    if partial_since is None:
                        partial_since = now
                else:
                    partial, partial_since = 0, None
                if elapsed >= ENTRY_SECONDS and (stable in (HOME, MENU) or
                        (reason in STOP_REASONS and same >= 2)):
                    result = view if stable in (HOME, MENU) else None
                    return True
                if elapsed >= budget or partial >= PARTIAL_FRAMES or (
                        partial_since is not None and now - partial_since >= PARTIAL_SECONDS):
                    result = PARTIAL if stable == ESTATE else view if stable in NEXT_PAGE else None
                    return True
            if elapsed >= budget:
                return True
            if stable in pages and not (entry and view == PARTIAL):
                result = view
                return True

        self.wait_until(sample, budget)
        if result is None:
            if entry and monotonic() - started >= ENTRY_TOTAL:
                self.flow.diagnostic += '，追加复核 3 轮'
            raise PageTimeout(f'未确认{pages[0]}（{self.flow.diagnostic}），已停止输入。{TAKEOVER}')
        if entry and (result == PARTIAL or result.page != ESTATE):
            self.flow.incomplete_evidence = True
            what = '已到城市地产但读数不全' if result == PARTIAL else '页面未切换'
            self.flow.notes.append(f'{what}（{self.flow.diagnostic}），未领取。')
        return result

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
            elif action == INCOME and self.flow.income_status_only:
                if not (current.page == ESTATE and current.ready and current.stage == view.stage
                        and current.milestone_ready == view.milestone_ready):
                    raise RuntimeError('点击前地产状态已变化，本次未点击。')
            elif current != view and not (action == BONUS and current.cooldown and view.cooldown
                    and 0 <= view.cooldown - current.cooldown <= 3
                    and replace(current, cooldown=view.cooldown) == view):
                raise RuntimeError('点击前页面或目标变化，本次未点击。')
            return current, self.boxes

        def valid(current, boxes):
            return current.page == view.page and (action == ESC or button(action, boxes) is not None)

        plan = ActionPlan('estate', f'estate-{self.actions+1}-{action}', view.page, action,
                          '等待新画面核验' if mutating else '等待新页面稳定', timeout=10, mutating=mutating)
        self.gateway.dispatch(plan, self.lease, driver=self.driver, observe_fresh=fresh,
                              target_ok=valid, driver_managed_pending=True)
        self.sent_at = monotonic()
        self.actions += 1
        self.claims += int(mutating)
        self.task.info_set('本次操作', action)
        self.task.sleep(.15 if mutating else .4)


class PageTimeout(RuntimeError):
    """无法确认安全页面，停止输入。"""


def run_estate_cycle(task, flow, driver, read_page, *, gateway, lease, live, scope,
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
