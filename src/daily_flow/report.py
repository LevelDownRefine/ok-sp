"""统一执行报告。默认不含邮件正文、原始 OCR 或截图。"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
import secrets

from src.daily import Observation
from src.daily_flow.contracts import ModuleResult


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
        note = self.summary()
        if self.notes:
            note += '；' + '；'.join(self.notes)
        return Observation('一键日常', tuple(item.to_item() for item in self.modules),
                           'OK BaseTask · 自动执行', note)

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
