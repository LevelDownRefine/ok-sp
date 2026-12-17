"""从 AutoEstateTask 提取的共享地产执行循环，不改变 EstateRun 的判定规则。"""
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any, Callable, Iterable

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import ActionPlan
from src.estate import ESTATE, pair
from src.estate_run import BONUS, ESC, INCOME, button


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


class FrameGate:
    """复用 OK TaskExecutor 的捕获时间，拒绝重复旧帧作为独立证据。

    OK 3.0.26 的 TaskExecutor.next_frame() 在 get_frame() 返回同一帧后赋值
    _last_frame_time = time.time()，因此相同或倒退时间一律视为旧帧。
    """

    def __init__(self):
        self._frame = None
        self._time = None

    def accept(self, frame: Any, executor: Any = None, *, client_size=None) -> Any:
        if frame is None:
            raise RuntimeError('未取得画面，停止输入。')
        if client_size is not None:
            from src.resolution import supported_size
            raw_size = getattr(frame, 'shape', ())[:2][::-1]
            if not supported_size(client_size) or tuple(raw_size) != tuple(client_size):
                raise RuntimeError(f'截图尺寸 {tuple(raw_size)} 与绑定客户区 {client_size} 不一致，停止输入。')
        stamp = getattr(executor, '_last_frame_time', None)
        if stamp is not None:
            if not isinstance(stamp, (int, float)) or stamp <= 0:
                raise RuntimeError('画面缺少有效捕获时间，停止读取。')
            if self._time is not None and stamp <= self._time:
                raise RuntimeError('重复或过期画面，停止读取。')
            self._time = stamp
        elif frame is self._frame:
            raise RuntimeError('重复画面对象，停止读取。')
        self._frame = frame
        from src.resolution import normalize_frame
        return normalize_frame(frame)


def estate_error_types() -> tuple[type[BaseException], ...]:
    try:
        import psutil
        import pywintypes
    except ImportError:
        return (RuntimeError, OSError)
    return (RuntimeError, OSError, psutil.Error, pywintypes.error)


def run_estate_cycle(task: Any, flow: Any, driver: Any, next_image: Callable[[], tuple[Any, Any, Any]], *,
                     gateway: Any, lease: Any, live: bool, scope: str,
                     allowed_actions: Iterable[str] | None = None,
                     error_types: tuple[type[BaseException], ...] = (RuntimeError, OSError)) -> EstateCycleResult:
    allowed = None if allowed_actions is None else frozenset(allowed_actions)
    action_count = verified_actions = mutating_dispatched = action_seq = 0
    locked_actions: list[str] = []
    error = ''
    try:
        while not flow.finished:
            check_task_runtime(task)
            expired = getattr(gateway, 'expired', None)
            if callable(expired) and expired():
                raise RuntimeError('超过总超时，未发送输入。')
            view, boxes, _ = next_image()
            check_task_runtime(task)
            task.info_set('识别页面', view.page)
            if view.page == ESTATE:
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
            if action:
                if allowed is not None and action not in allowed:
                    raise RuntimeError(f'操作 {action} 未纳入统一入口证据范围，未发送。')
                check_task_runtime(task)
                action_seq += 1
                mutating = action in (BONUS, INCOME)

                def observe_fresh() -> tuple[Any, Any]:
                    if live:
                        current, fresh, _ = next_image()
                        if monotonic() > flow.deadline:
                            raise RuntimeError('点击前页面或目标变化，本次未点击。')
                        if action == ESC:
                            if current.page != view.page:
                                raise RuntimeError('返回前页面变化，本次未发送。')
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
                    action_id=f'estate-{action_seq}-{action}',
                    expected_page=view.page,
                    target_key=action,
                    expected_effect='等待新画面核验' if mutating else '等待新页面稳定',
                    timeout=max(0.0, flow.deadline - monotonic()),
                    mutating=mutating,
                )
                gateway.dispatch(plan, lease, driver=driver, observe_fresh=observe_fresh,
                                 target_ok=target_ok, driver_managed_pending=True)
                action_count += 1
                if mutating:
                    mutating_dispatched += 1
                task.info_set('本次操作', action)
            if not flow.finished:
                task.sleep(.15)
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
