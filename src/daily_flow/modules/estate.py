"""城市地产自动适配器：复用 EstateRun、EstateSession 和现有 LiveInput。"""
from dataclasses import dataclass
from time import monotonic
from typing import Any

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.estate_runner import (
    EstateCycleResult,
    estate_error_types,
    run_estate_cycle,
)
from src.daily_flow.frame_gate import FrameGate
from src.daily_flow.window_retry import INTERRUPTIONS
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN
from src.estate_run import BONUS, ESC, INCOME, TAKEOVER, EstateRun, button

# 起始页首次 2 帧不满足时的只读复核轮数（#92），每轮 2 帧。
START_ROUNDS = 3
# 保留普通收益限定集合供回归测试。一键日常只用清零及冷却核验普通收益。
ESTATE_ALLOWED_ACTIONS = frozenset({ESC, CITY, '地产', INCOME})


@dataclass(frozen=True)
class _ReturnResume:
    """本轮已决定不领取、正在返回时被可恢复中断打断（#104）。只在同一轮（同一租约与网关）恢复时使用。"""
    lease: Any
    gateway: Any
    notes: tuple
    incomplete_evidence: bool
    skipped_cooldown: bool


def _read_estate(task, frame, threshold):
    from src.tasks.EstateTask import read_estate
    return read_estate(task, frame, threshold)


class EstateModule:
    module_id = 'estate'
    title = '城市地产'
    config_key = '城市地产'
    order = 10
    evidence_level = EvidenceLevel.LIVE_PARTIAL

    def __init__(self):
        self._resume = None

    @staticmethod
    def _page_reader(task, driver):
        gate = FrameGate()

        def read_page(frame):
            driver.check()
            frame = gate.accept(frame, task.executor, client_size=driver.size)
            from src.resolution import supported_size
            if (frame.shape[:2] != (1080,1920) or not supported_size(driver.size)
                    or task.executor.method.hwnd_window is not driver.hwnd_window
                    or driver.hwnd_window.hwnd != driver.target):
                raise RuntimeError('截图或绑定发生变化。')
            # 拒绝分类由共享执行循环 run_estate_cycle 记录（#90）。
            return _read_estate(task, frame, .75)
        return read_page

    @staticmethod
    def ensure_home(task, read_page, lease, gateway, *, resume=None):
        """确认连续两帧的安全起点。已在主菜单时直接继续，恢复时只允许退出。"""
        previous, gap, count = None, '未取得画面', 0
        expired = getattr(gateway, 'expired', None)

        def sample():
            nonlocal previous, gap, count
            lease.assert_valid()
            check_task_runtime(task)
            if callable(expired) and expired():
                raise RuntimeError('超过总超时，未发送输入。')
            view, boxes, logs = read_page(task.frame)
            count += 1
            page = resume.observe(view, logs).page if resume else view.page
            legal = False
            if page == UNKNOWN:
                gap = '当前页面未知' if resume else '起始页未知'
            elif not resume and page not in (HOME, MENU):
                gap = f'当前为{page}，不是主界面或主菜单'
            elif not resume and page == MENU and button(CITY, boxes) is None:
                gap = '主菜单未读到唯一城中动向入口'
            else:
                if previous == page:
                    return page, ''
                gap = '主界面与主菜单切换中' if previous else '仅一帧确认起始页'
                legal = True
            previous = page if legal else None
            if count >= 2 * (1 + START_ROUNDS):
                return None, f'{gap}；读取 {count} 帧，只读复核 {START_ROUNDS} 轮'

        return task.wait_until(sample, time_out=30, settle_time=0,
                               post_action=lambda: task.sleep(.2)) or (None, gap)

    def _keep_return(self, lease, gateway, flow, cycle):
        """返回阶段被可恢复中断打断且没有发出领取：记下来，窗口恢复后只继续返回。"""
        if (INTERRUPTIONS.resumable() and flow.returning and not flow.home and not cycle.pending
                and cycle.mutating_actions == 0):
            self._resume = _ReturnResume(
                lease, gateway, tuple(n for n in cycle.notes if n != cycle.error),
                cycle.incomplete_evidence, cycle.skipped_cooldown)

    @staticmethod
    def _record(task, flow):
        # 脱敏诊断：阶段、拒绝分类和帧数，不含整帧、OCR 原文或个人信息。
        text = getattr(flow, 'diagnosis', lambda: '')()
        if text:
            task.info_set('地产识别诊断', text)
            task.log_info('城市地产识别诊断：' + text)

    def _result(self, cycle: EstateCycleResult, flow: EstateRun) -> ModuleResult:
        if cycle.pending:
            status = ModuleStatus.UNCERTAIN
            note = cycle.error or '存在未核验提交，停止领取，不重试。'
        elif cycle.error:
            status = ModuleStatus.PARTIAL if cycle.verified_actions else ModuleStatus.FAILED
            diagnosis = getattr(flow, 'diagnosis', lambda: '')()
            note = cycle.error + ('；' + diagnosis if diagnosis else '')
        elif not flow.home:
            status = ModuleStatus.NOT_RETURNED
            note = '；'.join((*cycle.notes, '未确认返回主界面。'))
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
        # 只接受同一轮的返回记录；新一轮（新租约或网关）一律丢弃，照常从起始页开始。
        resume, self._resume = getattr(self, '_resume', None), None
        if resume is not None and not (resume.lease is lease and resume.gateway is gateway):
            resume = None
        flow = EstateRun(monotonic(), stop_uncertain=True, income_status_only=True)
        driver = None
        errors = estate_error_types()
        try:
            journal = getattr(gateway, 'journal', None)
            if journal is not None:
                journal.assert_clear()
            driver = task.executor.interaction.estate_input()
            read_page = self._page_reader(task, driver)
            if resume is not None:
                return self._resume_return(task, lease, gateway, driver, read_page, flow, resume, errors)
            start, gap = self.ensure_home(task, read_page, lease, gateway)
            if start is None:
                return ModuleResult(
                    module_id=self.module_id,
                    title=self.title,
                    status=ModuleStatus.FAILED,
                    evidence_level=self.evidence_level,
                    returned_home=False,
                    note=f'未确认稳定主界面或主菜单的城中动向入口（{gap}），未发送输入。',
                )
            # 起始页只读复核可能读满 8 帧：确认后再建本轮流程，导航时限从这里起算（#92）。
            flow = EstateRun(monotonic(), stop_uncertain=True, income_status_only=True)
            flow.expected = start
            cycle = run_estate_cycle(
                task, flow, driver, read_page, gateway=gateway, lease=lease, live=True,
                scope='一键日常 · 游戏窗口', allowed_actions=ESTATE_ALLOWED_ACTIONS | {BONUS},
                error_types=errors)
            self._keep_return(lease, gateway, flow, cycle)
            self._record(task, flow)
            return self._result(cycle, flow)
        except errors as error:
            if resume is not None and INTERRUPTIONS.resumable():
                self._resume = resume  # 恢复返回途中再次被打断：下次仍只继续返回
            self._record(task, flow)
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

    def _resume_return(self, task, lease, gateway, driver, read_page, flow, resume, errors):
        """同一轮窗口恢复后：不再点城中动向、地产或领取，只从已确认页面逐级 Esc 回主界面。"""
        page, gap = self.ensure_home(task, read_page, lease, gateway, resume=flow)
        if page is None:
            notes = (*resume.notes, f'窗口恢复后未确认当前页面（{gap}），未发送输入。{TAKEOVER}')
            return ModuleResult(
                module_id=self.module_id,
                title=self.title,
                status=ModuleStatus.NOT_RETURNED,
                evidence_level=self.evidence_level,
                returned_home=False,
                note='；'.join(notes),
            )
        flow = EstateRun(monotonic(), stop_uncertain=True, income_status_only=True)
        flow.resume_return(page, monotonic())
        flow.notes.extend(resume.notes)
        if '窗口恢复后继续返回，未再进入地产。' not in flow.notes:
            flow.notes.append('窗口恢复后继续返回，未再进入地产。')
        flow.incomplete_evidence = resume.incomplete_evidence
        flow.skipped_cooldown = resume.skipped_cooldown
        cycle = run_estate_cycle(
            task, flow, driver, read_page, gateway=gateway, lease=lease, live=True,
            scope='一键日常 · 游戏窗口', allowed_actions=frozenset({ESC}), error_types=errors)
        self._keep_return(lease, gateway, flow, cycle)
        self._record(task, flow)
        return self._result(cycle, flow)
