"""统一执行报告。默认不含邮件正文、原始 OCR 或截图。"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
import secrets

from src.daily import DONE, UNKNOWN, Item, Observation
from src.daily_flow.contracts import ModuleResult, ModuleStatus

# 原生任务页逐项展示。只换说法，不改模块状态或核验口径。
DONE_GROUP, SKIPPED, NOT_STARTED, TO_VERIFY, UNFINISHED = '已完成', '已跳过', '未开始', '待核验', '未完成'
GROUPS = (DONE_GROUP, SKIPPED, NOT_STARTED, TO_VERIFY, UNFINISHED)
_LABELS = {
    ModuleStatus.COMPLETED: (DONE_GROUP, '已完成'),
    ModuleStatus.SKIPPED_NO_WORK: (SKIPPED, '已跳过（无可领）'),
    ModuleStatus.SKIPPED_COOLDOWN: (SKIPPED, '已跳过（冷却中）'),
    ModuleStatus.NOT_AUTHORIZED: (SKIPPED, '已跳过（未授权）'),
    ModuleStatus.NOT_IMPLEMENTED: (SKIPPED, '已跳过（缺少适配）'),
    ModuleStatus.PENDING: (NOT_STARTED, '未开始'),
    ModuleStatus.UNCERTAIN: (TO_VERIFY, '待核验（结果不明）'),
    ModuleStatus.UNCONFIRMED: (TO_VERIFY, '待核验（结果未确认）'),
    ModuleStatus.PARTIAL: (UNFINISHED, '未完成（部分完成）'),
    ModuleStatus.NOT_RETURNED: (UNFINISHED, '未完成（未确认返回）'),
    ModuleStatus.FAILED: (UNFINISHED, '失败'),
}
RESULT_PREFIX = '结果 · '
RESULT_COUNTS = '结果统计'
_REASON_LIMIT = 80
# 说明由代码写入，个别会带异常原文。展示前再去掉异常原文、本地路径和长数字串（如 UID）。
_EXCEPTION = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*:\s.*$', re.S)
_PATH = re.compile(r'[^\s=，。；：、（）()「」]*(?:\\|/[^\s/，。；（）()]*/)[^\s，。；（）()「」]*')
_DIGITS = re.compile(r'\d{6,}')


def _clean(text: str) -> str:
    error = _EXCEPTION.match(text or '')
    if error:  # 「类型: 原文」整段只留类型，原文可能带识别文字或路径。
        return f'运行异常（{error.group(1)}）'
    parts = []
    for part in re.split(r'[；;\n]+', text or ''):
        part = part.strip()
        if not part:
            continue
        part = _DIGITS.sub('〈数字已隐藏〉', _PATH.sub('〈本地路径〉', part)).replace('@', '＠')
        if part not in parts:
            parts.append(part)
    text = '；'.join(parts)
    return text if len(text) <= _REASON_LIMIT else text[:_REASON_LIMIT - 1] + '…'


def status_label(result: ModuleResult) -> tuple[str, str]:
    """返回 (分组, 中文状态)。中途状态说明本项被打断，按未完成展示。"""
    return _LABELS.get(result.status, (UNFINISHED, '未完成（已中断）'))


def display_reason(result: ModuleResult) -> str:
    return _clean(result.note) or ('已核验' if result.status is ModuleStatus.COMPLETED else '未给出原因')


def final_modules(modules: list[ModuleResult]) -> list[ModuleResult]:
    """同一模块只保留最后一次结果，位置按首次出现。"""
    latest: dict[str, ModuleResult] = {}
    for module in modules:
        latest[module.module_id] = module
    return list(latest.values())


def result_rows(report: 'DailyReport') -> list[tuple[str, str]]:
    """任务页逐项展示的 (键, 值)。完成项只写状态，其余写具体原因。"""
    modules = final_modules(report.modules)
    counts = {group: 0 for group in GROUPS}
    rows = []
    for module in modules:
        group, label = status_label(module)
        counts[group] += 1
        value = label if module.status is ModuleStatus.COMPLETED else f'{label}：{display_reason(module)}'
        rows.append((RESULT_PREFIX + module.display_name(), value))
    total = ' · '.join(f'{group} {counts[group]}' for group in GROUPS)
    return [(RESULT_COUNTS, total if modules else '本轮没有项目结果'), *rows]


def format_results(report: 'DailyReport') -> str:
    return '\n'.join(f'{key}：{value}' for key, value in result_rows(report))


def insert_skipped(report: 'DailyReport', result: ModuleResult, order: int,
                   orders: dict[str, int]) -> None:
    """把构建模块时就跳过的项目按模块顺序放进报告；已在报告中的同名模块不重复加入。"""
    if any(module.module_id == result.module_id for module in report.modules):
        return
    index = next((i for i, module in enumerate(report.modules)
                  if orders.get(module.module_id, order) > order), len(report.modules))
    report.modules.insert(index, result)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


@dataclass
class DailyReport:
    run_id: str
    started_at: str
    finished_at: str | None = None
    overall_status: str = 'pending'
    modules: list[ModuleResult] = field(default_factory=list)
    action_count: int = 0
    verified_count: int = 0
    pending: bool = False
    returned_home: bool | None = None
    notes: list[str] = field(default_factory=list)

    @classmethod
    def create(cls) -> 'DailyReport':
        return cls(run_id=secrets.token_hex(4), started_at=_now())

    def finish(self, status: str) -> 'DailyReport':
        self.overall_status = status
        self.finished_at = _now()
        return self

    def summary(self) -> str:
        home = {True: '是', False: '否', None: '未确认'}[self.returned_home]
        status = {'completed': '完成', 'partial': '部分完成', 'not_authorized': '未授权',
                  'no_work': '无启用项目', 'busy': '已有任务在运行', 'uncertain': '结果待核验',
                  'not_returned': '未确认返回', 'failed': '有模块失败', 'unconfirmed': '结果未确认',
                  'timed_out': '总超时'}.get(self.overall_status, self.overall_status)
        return (f'一键日常 · {status} · 动作 {self.action_count} / '
                f'已核验 {self.verified_count} · 返回主界面 {home}')

    def to_observation(self) -> Observation:
        note = self.summary() + '；' + result_rows(self)[0][1]
        notes = [text for text in (_clean(note) for note in self.notes) if text]
        if notes:
            note += '；' + '；'.join(notes)
        items = tuple(Item(module.display_name(), module.status.value, display_reason(module),
                           DONE if module.status is ModuleStatus.COMPLETED else UNKNOWN, '模块')
                      for module in final_modules(self.modules))
        return Observation('一键日常', items, 'OK BaseTask · 自动执行', note)

    def as_dict(self) -> dict:
        data = asdict(self)
        data['modules'] = [module.as_dict() for module in self.modules]
        return data

    def save(self, directory: Path | str | None = None) -> Path:
        folder = Path(directory or 'reports/daily')
        folder.mkdir(parents=True, exist_ok=True)
        safe_id = re.sub(r'[^0-9A-Za-z_.-]+', '_', self.run_id) or 'run'
        date = self.started_at[:10]
        target = folder / f'{date}-{safe_id}.json'
        tmp = target.with_suffix(target.suffix + '.tmp')
        tmp.write_text(json.dumps(self.as_dict(), ensure_ascii=False, indent=2), encoding='utf8')
        tmp.replace(target)
        return target
