"""城市地产自动适配器：复用 EstateRun、EstateSession 和现有 LiveInput。"""
from time import monotonic

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.modules.estate_dispatch import RunningDispatch, read_running_dispatch
from src.daily_flow.contracts import EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.estate_runner import (
    EstateCycleResult,
    FrameGate,
    estate_error_types,
    run_estate_cycle,
)
from src.estate import CITY, ESTATE, HOME, MENU
from src.estate_run import BONUS, ESC, INCOME, EstateRun, button

# 保留普通收益限定集合供回归测试。PC 任务复用独立地产的两项领取与差额规则。
ESTATE_ALLOWED_ACTIONS = frozenset({ESC, CITY, '地产', INCOME})


def _read_estate(task, frame, threshold):
    from src.tasks.EstateTask import read_estate
    return read_estate(task, frame, threshold)


class EstateModule:
    module_id = 'estate'
    title = '城市地产'
    config_key = '城市地产'
    order = 10
    evidence_level = EvidenceLevel.LIVE_PARTIAL

    @staticmethod
    def _next_image(task, driver):
        gate = FrameGate()

        def next_image(*, check_dispatch=False):
            driver.check()
            frame = task.next_frame()
            gate.accept(frame, task.executor)
            if (frame.shape[:2] != driver.size[::-1]
                    or task.executor.method.hwnd_window is not driver.hwnd_window
                    or driver.hwnd_window.hwnd != driver.target):
                raise RuntimeError('截图或绑定发生变化。')
            view, boxes, logs = _read_estate(task, frame, .75)
            if check_dispatch and view.page not in (HOME, MENU, CITY, ESTATE) and hasattr(task, 'ocr'):
                busy = read_running_dispatch(frame, task)
                if busy:
                    return busy, boxes, logs
            return view, boxes, logs
        return next_image

    @staticmethod
    def _initial_page(task, next_image, lease) -> str | RunningDispatch | None:
        previous = None
        city_entry = None
        for _ in range(2):
            lease.assert_valid()
            view, boxes, _ = next_image(check_dispatch=True)
            check_task_runtime(task)
            if isinstance(view, RunningDispatch):
                if isinstance(previous, RunningDispatch):
                    if view.name == previous.name and 0 <= previous.seconds-view.seconds <= 5:
                        return view
                    return None
                if previous is not None:
                    return None
                previous = view
                task.sleep(.2)
                continue
            if isinstance(previous, RunningDispatch):
                return None
            if view.page not in (HOME, MENU, CITY, ESTATE) or (previous and previous.page != view.page):
                return None
            if view.page == MENU and button(CITY, boxes) is None:
                return None
            if view.page == CITY:
                point = button('地产', boxes)
                if point is None or (city_entry is not None and point != city_entry):
                    return None
                city_entry = point
            # Full estate panel with two verified wallet fields, not a bare title
            # or transition. EstateRun still obtains its own stable claim baseline.
            if view.page == ESTATE and (view.stage is None or None in view.balance
                    or previous and (view.stage, view.balance) != (previous.stage, previous.balance)):
                return None
            if previous is None:
                task.sleep(.2)
            previous = view
        return previous.page

    def _result(self, cycle: EstateCycleResult, flow: EstateRun) -> ModuleResult:
        if cycle.pending:
            status = ModuleStatus.UNCERTAIN
            note = cycle.error or '存在未核验提交，停止领取，不重试。'
        elif cycle.error:
            status = ModuleStatus.PARTIAL if cycle.verified_actions else ModuleStatus.FAILED
            note = cycle.error
        elif not flow.home:
            status = ModuleStatus.NOT_RETURNED
            note = '未确认返回主界面。'
        elif cycle.incomplete_evidence:
            status = ModuleStatus.PARTIAL if cycle.verified_actions else ModuleStatus.UNCONFIRMED
            note = '；'.join(cycle.notes) or '收益或基线证据不完整。'
        elif cycle.locked_actions:
            status = ModuleStatus.PARTIAL if cycle.verified_actions else ModuleStatus.UNCONFIRMED
            note = '；'.join(cycle.notes) or '存在未纳入统一入口证据范围的操作，已锁定。'
        elif cycle.verified_actions < cycle.mutating_actions:
            status = ModuleStatus.PARTIAL
            note = '；'.join(cycle.notes) or '部分领取已核验，仍有未完成项目。'
        elif cycle.mutating_actions == 0:
            status = ModuleStatus.SKIPPED_COOLDOWN if cycle.skipped_cooldown else ModuleStatus.SKIPPED_NO_WORK
            note = '；'.join(cycle.notes) or '没有可执行项目。'
        else:
            status = ModuleStatus.COMPLETED
            note = '；'.join(cycle.notes) or '已完成并返回主界面。'
        return ModuleResult(
            module_id=self.module_id,
            title=self.title,
            status=status,
            evidence_level=self.evidence_level,
            actions=cycle.actions,
            verified_actions=cycle.verified_actions,
            returned_home=flow.home,
            note=note,
        )

    def run(self, task, lease, gateway) -> ModuleResult:
        flow = EstateRun(monotonic(), stop_uncertain=True, allow_single_column_extra=True)
        driver = None
        errors = estate_error_types()
        try:
            journal = getattr(gateway, 'journal', None)
            if journal is not None:
                journal.assert_clear()
            driver = task.executor.interaction.estate_input()
            next_image = self._next_image(task, driver)
            start = self._initial_page(task, next_image, lease)
            if isinstance(start, RunningDispatch):
                return ModuleResult(
                    module_id=self.module_id, title=self.title, status=ModuleStatus.SKIPPED_NO_WORK,
                    evidence_level=self.evidence_level, returned_home=False,
                    note=f'{start.name} 协助队伍正在执行，剩余约 {start.seconds // 60} 分钟，未召回、未重派。')

            if start is None:
                return ModuleResult(
                    module_id=self.module_id,
                    title=self.title,
                    status=ModuleStatus.FAILED,
                    evidence_level=self.evidence_level,
                    returned_home=False,
                    note='未确认稳定主界面、主菜单、城中动向的地产入口或地产面板，未发送输入。',
                )
            flow.expected = start
            cycle = run_estate_cycle(
                task, flow, driver, next_image, gateway=gateway, lease=lease, live=True,
                scope='一键日常 · 游戏窗口', allowed_actions=ESTATE_ALLOWED_ACTIONS | {BONUS},
                error_types=errors)
            return self._result(cycle, flow)
        except errors as error:
            note = str(error)
            status = ModuleStatus.UNCERTAIN if any(
                word in note.lower() for word in ('未核验', '未核实', 'pending')) else ModuleStatus.FAILED
            return ModuleResult(
                module_id=self.module_id,
                title=self.title,
                status=status,
                evidence_level=self.evidence_level,
                returned_home=flow.home,
                note=note,
            )
        finally:
            if driver is not None and hasattr(driver, 'hwnd_window'):
                monitors = getattr(driver.hwnd_window, 'visible_monitors', ())
                if driver in monitors:
                    monitors.remove(driver)
