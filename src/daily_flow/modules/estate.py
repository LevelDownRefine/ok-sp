"""城市地产自动适配器：复用 EstateRun、EstateSession 和现有 LiveInput。"""
from time import monotonic

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.contracts import EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.estate_runner import (
    EstateCycleResult,
    estate_error_types,
    run_estate_cycle,
)
from src.daily_flow.frame_gate import FrameGate
from src.estate import CITY, HOME, MENU, UNKNOWN
from src.estate_run import BONUS, ESC, INCOME, EstateRun, button

# 起始页首次 2 帧不满足时的只读复核轮数（#92），每轮 2 帧。
START_ROUNDS = 3
# 保留普通收益限定集合供回归测试。一键日常只用清零及冷却核验普通收益。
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

        def next_image():
            driver.check()
            frame = task.next_frame()
            frame = gate.accept(frame, task.executor, client_size=driver.size)
            from src.resolution import supported_size
            if (frame.shape[:2] != (1080,1920) or not supported_size(driver.size)
                    or task.executor.method.hwnd_window is not driver.hwnd_window
                    or driver.hwnd_window.hwnd != driver.target):
                raise RuntimeError('截图或绑定发生变化。')
            # 拒绝分类由共享执行循环 run_estate_cycle 记录（#90）。
            return _read_estate(task, frame, .75)
        return next_image

    @staticmethod
    def _initial_page(task, next_image, lease) -> tuple[str | None, str]:
        """点击「城中动向」前的起始页确认（#92）：只读，不发送输入。

        连续两张独立新帧确认同一合法起点（主界面，或入口唯一的主菜单）才返回该页。
        首次 2 帧不满足时最多再做 3 轮、每轮 2 帧的只读复核，容许切回前台、主界面与
        主菜单切换和入口迟到。从未满足时返回 (None, 具体缺口)。失焦、切窗或用户接管
        由 next_image 抛出，原样向上，不做恢复点击。
        """
        frames = 2 * (1 + START_ROUNDS)
        previous, gap = None, '未取得画面'
        for count in range(1, frames + 1):
            lease.assert_valid()
            view, boxes, _ = next_image()
            check_task_runtime(task)
            page = view.page
            legal = page == HOME or (page == MENU and button(CITY, boxes) is not None)
            if legal and previous == page:
                return page, ''
            if page == UNKNOWN:
                gap = '起始页未知'
            elif page not in (HOME, MENU):
                gap = f'当前为{page}，不是主界面或主菜单'
            elif not legal:
                gap = '主菜单未读到唯一城中动向入口'
            elif previous is not None:
                gap = '主界面与主菜单切换中'
            else:
                gap = '仅一帧确认起始页'
            previous = page if legal else None
            if count < frames:
                task.sleep(.2)
        return None, f'{gap}；读取 {frames} 帧，只读复核 {START_ROUNDS} 轮'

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
        flow = EstateRun(monotonic(), stop_uncertain=True, income_status_only=True)
        driver = None
        errors = estate_error_types()
        try:
            journal = getattr(gateway, 'journal', None)
            if journal is not None:
                journal.assert_clear()
            driver = task.executor.interaction.estate_input()
            next_image = self._next_image(task, driver)
            start, gap = self._initial_page(task, next_image, lease)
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
                task, flow, driver, next_image, gateway=gateway, lease=lease, live=True,
                scope='一键日常 · 游戏窗口', allowed_actions=ESTATE_ALLOWED_ACTIONS | {BONUS},
                error_types=errors)
            self._record(task, flow)
            return self._result(cycle, flow)
        except errors as error:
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
