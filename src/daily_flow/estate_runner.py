"""从 AutoEstateTask 提取的共享地产执行循环，不改变 EstateRun 的判定规则。"""
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any, Callable, Iterable

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import ActionPlan
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN, pair
from src.estate_run import BONUS, ESC, INCOME, PARTIAL, button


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


def run_estate_cycle(task: Any, flow: Any, driver: Any, read_page: Callable[[Any], tuple[Any, Any, Any]], *,
                     gateway: Any, lease: Any, live: bool, scope: str,
                     allowed_actions: Iterable[str] | None = None,
                     error_types: tuple[type[BaseException], ...] = (RuntimeError, OSError)) -> EstateCycleResult:
    allowed = None if allowed_actions is None else frozenset(allowed_actions)
    observe = getattr(flow, 'observe', None)

    def observe_frame(frame):
        # 一键日常与独立入口共用：记下本帧拒绝分类，标题已确认但读数不全时换成 PARTIAL（#90）。
        view, boxes, logs = read_page(frame)
        return (observe(view, logs) if callable(observe) else view), boxes, logs

    action_count = verified_actions = mutating_dispatched = 0
    locked_actions: list[str] = []
    error = ''

    view, boxes = None, []
    start_frames, previous_start = 0, None

    def ensure_start():
        """复用首组稳定帧。中断恢复只允许返回，正常启动必须在大世界或主菜单。"""
        nonlocal start_frames, previous_start
        start_frames += 1
        page = view.page
        previous, previous_start = previous_start, None
        if page == UNKNOWN:
            gap = '起始页未知'
        elif not flow.returning and page not in (HOME, MENU):
            gap = f'当前为{page}，不是主界面或主菜单'
        elif not flow.returning and page == MENU and button(CITY, boxes) is None:
            gap = '主菜单未读到唯一城中动向入口'
        elif previous and previous.page == page:
            flow.session.last = previous
            if flow.returning:
                flow.resume_return(page, monotonic())
            return True
        else:
            previous_start = view
            gap = '主界面与主菜单切换中' if previous else '仅一帧确认起始页'
        if start_frames >= 8:
            raise RuntimeError(f'未确认稳定起点（{gap}；读取 8 帧，只读复核 3 轮），未发送输入。')
        return False

    def decide():
        nonlocal verified_actions, view, boxes
        lease.assert_valid()
        check_task_runtime(task)
        expired = getattr(gateway, 'expired', None)
        if callable(expired) and expired():
            raise RuntimeError('超过总超时，未发送输入。')
        view, boxes, _ = observe_frame(task.frame)
        check_task_runtime(task)
        task.info_set('识别页面', view.page)
        if not action_count and not ensure_start():
            return None
        if view == PARTIAL:
            # 已确认地产页但读数不全（#79），不显示 '? / ?' 或 None。
            for name in ('普通收益', '余额', '里程碑可领', '冷却秒数'):
                task.info_set(name, '读数不全')
        elif view.page == ESTATE:
            task.info_set('普通收益', pair(view.amount))
            task.info_set('余额', pair(view.balance))
            task.info_set('里程碑可领', str(view.milestone_ready))
            task.info_set('冷却秒数', str(view.cooldown))
        tick_view = view
        locked_milestone = allowed is not None and BONUS not in allowed and view.milestone_ready is True
        if locked_milestone:
            tick_view = replace(view, milestone_ready=False)
        pending = flow.pending
        notes_before = len(flow.notes)
        action = flow.tick(tick_view, monotonic())
        if locked_milestone:
            if BONUS not in locked_actions:
                locked_actions.append(BONUS)
            for index in range(notes_before, len(flow.notes)):
                if flow.notes[index] == '里程碑未亮，跳过。':
                    flow.notes[index] = '里程碑操作未纳入统一入口证据范围，已锁定。'
                    break
        if pending and pending != flow.pending:
            driver.confirmed(pending)
            verified_actions += 1
            task.info_set('到账核验', pending)
        return action or flow.finished

    try:
        while not flow.finished:
            # wait_until 每轮先取帧。等待只读判定，点击始终放在回调外。
            action = task.wait_until(decide, time_out=30, settle_time=0,
                                     post_action=lambda: task.sleep(.15))
            if flow.finished:
                break
            if not action:
                raise RuntimeError('等待地产操作超时，已停止输入。')
            if allowed is not None and action not in allowed:
                raise RuntimeError(f'操作 {action} 未纳入统一入口证据范围，未发送。')
            check_task_runtime(task)
            mutating = action in (BONUS, INCOME)

            def observe_fresh() -> tuple[Any, Any]:
                if live:
                    current, fresh, _ = observe_frame(task.next_frame())
                    checked = getattr(flow, 'checked', None)
                    if callable(checked):
                        # 复读帧被拒会中止本轮，tick 不再运行；先记下它的分类再判断。
                        checked(current, monotonic())
                    if monotonic() > flow.deadline:
                        raise RuntimeError('点击前复读超时（超过本步时限），本次未发送。')
                    if action == ESC:
                        if current.page != view.page:
                            raise RuntimeError('返回前页面变化，本次未发送。')
                    elif (action == INCOME and getattr(flow, 'income_status_only', False)):
                        # 收益仍可领取、阶段及里程碑状态未变化才允许使用当前帧的真实按钮。
                        if not (current.page == ESTATE and current.ready and view.ready
                                and view.stage is not None and current.stage == view.stage
                                and current.milestone_ready == view.milestone_ready):
                            raise RuntimeError('点击前地产状态已变化，本次未点击。')
                    elif (current != view and not (
                            action == BONUS and current.cooldown is not None
                            and view.cooldown is not None and 0 < current.cooldown <= view.cooldown
                            and view.cooldown-current.cooldown <= 3
                            and replace(current, cooldown=view.cooldown) == view)):
                        raise RuntimeError('点击前页面或目标变化，本次未点击。')
                    return current, fresh
                return view, boxes

            def target_ok(current: Any, fresh: Any) -> bool:
                if current.page != view.page:
                    return False
                return action == ESC or button(action, fresh) is not None

            plan = ActionPlan(
                module_id='estate',
                action_id=f'estate-{action_count + 1}-{action}',
                expected_page=view.page,
                target_key=action,
                expected_effect='等待新画面核验' if mutating else '等待新页面稳定',
                timeout=max(0.0, flow.deadline - monotonic()),
                mutating=mutating,
            )
            gateway.dispatch(plan, lease, driver=driver, observe_fresh=observe_fresh,
                             target_ok=target_ok, driver_managed_pending=True)
            # 驱动已发送：入页计时从这里开始，发送前复读和前台核对不占用等待时间（#90）。
            dispatched = getattr(flow, 'dispatched', None)
            if callable(dispatched):
                dispatched(action, monotonic())
            action_count += 1
            if mutating:
                mutating_dispatched += 1
            task.info_set('本次操作', action)
            task.sleep(.15 if mutating else .4)
    except error_types as exc:
        error = str(exc)
        flow.notes.append(error)
        if getattr(driver, 'pending', None):
            flow.notes.append('未核实提交结果，停止领取。')
        task.log_info(str(exc))

    report = flow.report(scope)
    task.info_set('任务结果', report)
    pending = getattr(driver, 'pending', None)
    if mutating_dispatched > verified_actions and not pending:
        pending = '结果不明'
    return EstateCycleResult(
        report=report,
        home=flow.home,
        pending=pending,
        actions=action_count,
        mutating_actions=mutating_dispatched,
        verified_actions=verified_actions,
        incomplete_evidence=getattr(flow, 'incomplete_evidence', False),
        skipped_cooldown=getattr(flow, 'skipped_cooldown', False),
        locked_actions=tuple(locked_actions),
        error=error,
        notes=tuple(flow.notes),
    )
