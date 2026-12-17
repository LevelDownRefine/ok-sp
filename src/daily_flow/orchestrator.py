"""一键日常总调度。只编排已有能力，不实现第二套截图、OCR、输入或任务队列。"""
from math import isfinite
from time import monotonic
from typing import Any, Iterable

from src.daily_flow.actions import (
    ActionGateway,
    LeaseBusy,
    WindowLeaseManager,
    check_task_runtime,
    default_lease_manager,
)
from src.daily_flow.contracts import (
    AUTO_EVIDENCE,
    DailyModule,
    EvidenceLevel,
    ModuleResult,
    ModuleStatus,
)
from src.daily_flow.report import DailyReport

START_AT = '从哪项开始'
START_ALL = '从头开始'
START_MODULES = {
    '城市地产': 'estate', '活动签到': 'signin', '邮件': 'mail',
    '历练': 'training', '城中漫游/足迹': 'roam', '侦探行令': 'detective',
}


class DailyOrchestrator:
    def __init__(self, task: Any, modules: Iterable[DailyModule], actions: ActionGateway, *,
                 config: dict | None = None, lease_manager: WindowLeaseManager | None = None,
                 clock=monotonic, propagate_exceptions: tuple[type[BaseException], ...] = ()):
        self.task = task
        self.modules = sorted(modules, key=lambda module: module.order)
        self.actions = actions
        self.config = config if config is not None else getattr(task, 'config', {})
        self.lease_manager = lease_manager or default_lease_manager()
        self.clock = clock
        self.propagate_exceptions = propagate_exceptions

    def _enabled(self, module: DailyModule) -> bool:
        key = getattr(module, 'config_key', getattr(module, 'title', module.module_id))
        return bool(self.config.get(key, True))

    @staticmethod
    def _evidence(module: DailyModule) -> EvidenceLevel:
        return getattr(module, 'evidence_level', EvidenceLevel.BLOCKED)

    @staticmethod
    def _result(module: DailyModule, status: ModuleStatus, note: str = '',
                evidence: EvidenceLevel | None = None, **fields: Any) -> ModuleResult:
        return ModuleResult(
            module_id=module.module_id,
            title=getattr(module, 'title', ''),
            status=status,
            evidence_level=evidence or DailyOrchestrator._evidence(module),
            note=note,
            **fields,
        )

    def run(self) -> DailyReport:
        report = DailyReport.create()
        enabled = [module for module in self.modules if self._enabled(module)]

        if self.config.get('自动执行授权') is not True:
            for module in enabled:
                report.modules.append(self._result(
                    module, ModuleStatus.NOT_AUTHORIZED,
                    '未确认自动执行授权，未发送任何输入。'))
            report.notes.append('未确认自动执行授权；只读诊断请使用原有独立入口。')
            return report.finish('not_authorized')

        if self.actions.journal.has_pending():
            message = self.actions.journal.pending_message()
            for module in enabled:
                report.modules.append(self._result(module, ModuleStatus.UNCERTAIN, message))
            report.pending = True
            report.notes.append(message)
            return report.finish('uncertain')

        if not enabled:
            report.notes.append('没有启用任何模块，未执行。')
            return report.finish('no_work')

        start = self.config.get(START_AT, START_ALL)
        if start != START_ALL:
            module_id = START_MODULES.get(start) if isinstance(start, str) else None
            index = next((i for i, module in enumerate(enabled) if module.module_id == module_id), None)
            if index is None or self._evidence(enabled[index]) not in AUTO_EVIDENCE:
                report.notes.append('所选起点未启用或不支持自动执行；未运行任何模块。')
                return report.finish('start_unavailable')
            report.notes.append(f'从「{start}」接着运行，前面的模块未重跑。')
            enabled = enabled[index:]

        try:
            value = self.config.get('总超时（秒）', 0)
            if type(value) not in (int, float, str):
                raise ValueError('invalid timeout type')
            timeout = float(value)
            if not isfinite(timeout) or timeout < 0:
                raise ValueError('invalid timeout')
        except (ValueError, OverflowError):
            note = '总超时设置无效，未运行任何模块。'
            report.notes.append(note)
            report.modules.extend(self._result(module, ModuleStatus.FAILED, note)
                                  for module in enabled)
            return report.finish('failed')

        try:
            lease = self.lease_manager.acquire()
        except LeaseBusy as error:
            report.notes.append(str(error))
            return report.finish('busy')

        try:
            deadline = self.clock() + timeout if timeout > 0 else None
            self.actions.deadline = deadline
            self.actions.clock = self.clock
            stopped = False
            for index, module in enumerate(enabled):
                check_task_runtime(self.task)
                if stopped:
                    report.modules.append(self._result(
                        module, ModuleStatus.PENDING, '前序步骤停止，未执行。'))
                    continue
                if deadline is not None and self.clock() >= deadline:
                    stopped = True
                    report.modules.append(self._result(
                        module, ModuleStatus.FAILED, '超过总超时，未执行。'))
                    continue
                if self.actions.journal.has_pending():
                    message = self.actions.journal.pending_message()
                    report.pending = True
                    stopped = True
                    report.modules.append(self._result(
                        module, ModuleStatus.UNCERTAIN, message))
                    report.notes.append(message)
                    continue

                evidence = self._evidence(module)
                if evidence not in AUTO_EVIDENCE:
                    report.modules.append(self._result(
                        module, ModuleStatus.NOT_IMPLEMENTED,
                        f'尚未完成实机自动闭环（{evidence.value}），禁止自动输入。',
                        evidence=evidence))
                    continue

                if hasattr(self.task, 'info_set'):
                    self.task.info_set('当前模块', module.title)
                following = enabled[index+1] if index+1 < len(enabled) else None
                keep_menu = (getattr(module, 'supports_menu', False) is True
                             and getattr(following, 'supports_menu', False) is True
                             and self._evidence(following) in AUTO_EVIDENCE)
                try:
                    options = {'keep_menu': True} if keep_menu else {}
                    result = module.run(self.task, lease, self.actions, **options)
                except Exception as error:
                    if self.propagate_exceptions and isinstance(error, self.propagate_exceptions):
                        raise
                    result = self._result(
                        module, ModuleStatus.FAILED,
                        f'{type(error).__name__}: {error}', returned_home=False)

                if not isinstance(result, ModuleResult):
                    result = self._result(
                        module, ModuleStatus.FAILED, '模块返回了无效结果。', returned_home=False)

                if result.returned_menu and not (keep_menu and result.status in (
                        ModuleStatus.COMPLETED, ModuleStatus.SKIPPED_NO_WORK)):
                    result.returned_menu = False
                    result.returned_home = False
                report.modules.append(result)
                report.action_count += result.actions
                report.verified_count += result.verified_actions
                if result.status is ModuleStatus.UNCERTAIN:
                    report.pending = True
                    stopped = True
                    report.notes.append(f'{result.display_name()} 结果不明，停止后续自动输入。')
                elif result.returned_home is not True and not result.returned_menu:
                    stopped = True
                    report.notes.append(
                        f'{result.display_name()} 未确认返回主界面，停止后续自动模块。')

            if self.actions.journal.has_pending():
                report.pending = True

            if report.pending:
                status = 'uncertain'
            elif any(result.status is ModuleStatus.NOT_RETURNED
                     or (result.status not in {
                         ModuleStatus.NOT_IMPLEMENTED, ModuleStatus.PENDING, ModuleStatus.NOT_AUTHORIZED}
                         and result.returned_home is not True and not result.returned_menu)
                     for result in report.modules):
                status = 'not_returned'
            elif any(result.status is ModuleStatus.FAILED for result in report.modules):
                status = 'failed'
            elif any(result.status is ModuleStatus.UNCONFIRMED for result in report.modules):
                status = 'unconfirmed'
            elif any(result.status is ModuleStatus.NOT_AUTHORIZED for result in report.modules):
                # 子模块可在开始前失去授权；没执行的后续项不能算整轮完成。
                progressed = report.verified_count > 0 or any(
                    result.status is ModuleStatus.COMPLETED for result in report.modules)
                status = 'partial' if progressed else 'not_authorized'
            elif all(result.status in (ModuleStatus.COMPLETED, ModuleStatus.SKIPPED_NO_WORK,
                                       ModuleStatus.SKIPPED_COOLDOWN) for result in report.modules):
                status = 'completed'
            else:
                status = 'partial'

            homes = [result.returned_home for result in report.modules
                     if result.returned_home is not None]
            report.returned_home = homes[-1] if homes else None
            return report.finish(status)
        finally:
            lease.release()
