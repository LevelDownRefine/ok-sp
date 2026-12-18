"""跨模块提交记录。结果不明时保留记录，任何模块都不得自动清除。"""
from datetime import datetime
import json
import os
from pathlib import Path
import time

from src.daily_flow.contracts import ActionPlan

DEFAULT_PENDING_PATH = Path('configs/daily-pending.json')
LEGACY_ESTATE_PENDING_PATH = Path('configs/estate-pending.txt')


class PendingOperationError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


class ActionJournal:
    """单文件 pending 记录；兼容旧的 estate-pending.txt，不自动清理它。"""

    def __init__(self, path: Path | str = DEFAULT_PENDING_PATH,
                 legacy_path: Path | str = LEGACY_ESTATE_PENDING_PATH, *, _local_vine=False):
        self.path = Path(path)
        self.legacy_path = Path(legacy_path)
        self._local_vine = _local_vine

    def vine_shop(self):
        if self._local_vine:
            return self
        return ActionJournal(self.path.with_name(self.path.stem + '-vine-shop.json'),
                             self.legacy_path, _local_vine=True)

    @staticmethod
    def _is_vine_shop_record(record):
        return (isinstance(record, dict) and record.get('module_id') == 'vine'
                and record.get('action_id') == 'shop_upgrade' and record.get('expected_page') == 'shop'
                and record.get('target_key') == 'vine_upgrade'
                and isinstance(record.get('token'), str)
                and record['token'].startswith('vine:shop_upgrade:'))

    def _scope_legacy_vine_shop(self):
        # 只迁移明确属于本局秘密线索商店的记录。不迁移其他消费、损坏或未知记录。
        if self._local_vine or not self.path.is_file():
            return
        child = self.vine_shop()
        if child.path.exists():
            return
        try:
            if self._is_vine_shop_record(self._read()):
                self.path.rename(child.path)
        except (OSError, PendingOperationError):
            return  # 无法迁移时仍保留原保护。

    def archive_vine_shop_after_new_game(self):
        if not self._local_vine or not self.path.is_file():
            return False
        try:
            if not self._is_vine_shop_record(self._read()):
                return False
            history = self.path.parent / 'vine-shop-history'
            history.mkdir(exist_ok=True)
            self.path.rename(history / f'not-verified-new-game-{time.time_ns()}.json')
            return True
        except (OSError, PendingOperationError):
            return False

    def has_pending(self) -> bool:
        self._scope_legacy_vine_shop()
        return self.path.exists() or self.legacy_path.exists()

    def pending_message(self) -> str:
        self._scope_legacy_vine_shop()
        if self.legacy_path.exists():
            return '存在旧的 estate-pending.txt，禁止新的自动输入；请先人工核对并归档。'
        if self.path.exists():
            return '存在未核验的日常操作记录，禁止新的自动输入；请先人工核对。'
        return ''

    def assert_clear(self) -> None:
        message = self.pending_message()
        if message:
            raise PendingOperationError(message)

    def begin(self, plan: ActionPlan) -> str:
        self.assert_clear()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        token = f'{plan.module_id}:{plan.action_id}:{time.time_ns()}'
        record = {
            'token': token,
            'module_id': plan.module_id,
            'action_id': plan.action_id,
            'target_key': plan.target_key,
            'expected_page': plan.expected_page,
            'expected_effect': plan.expected_effect,
            'created_at': _now(),
            'uncertain': '',
        }
        with self.path.open('x', encoding='utf8') as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        return token

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, ValueError) as error:
            raise PendingOperationError('待核验记录无法读取，保留原记录并停止输入。') from error

    def check_overlay_close(self, token: str, module_id: str) -> None:
        if self.legacy_path.exists():
            raise PendingOperationError('地产待核验记录存在')
        record = self._read()
        allowed = {'signin': {'signin_claim', 'calendar_claim'},
                   'detective': {'pass_track_claim', 'pass_tasks_claim'},
                   'mail': {'mail_claim', 'mail_all'}, 'roam': {'footprint_claim'}}
        if (not isinstance(record, dict) or record.get('token') != token
                or module_id not in allowed or record.get('module_id') != module_id
                or record.get('target_key') not in allowed[module_id]
                or record.get('overlay_close_attempted')):
            raise PendingOperationError('本次弹层关闭权限无效')

    def reserve_overlay_close(self, token: str, module_id: str) -> None:
        self.check_overlay_close(token, module_id)
        record = self._read()
        record['overlay_close_attempted'] = True
        tmp = self.path.with_suffix(self.path.suffix + '.close.tmp')
        with tmp.open('w', encoding='utf8') as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(self.path)

    def confirm(self, token: str, evidence: str = '') -> None:
        record = self._read()
        if record.get('token') != token:
            raise PendingOperationError('待核验记录与本次回执不匹配，保留原记录。')
        if not str(evidence).strip():
            raise PendingOperationError('缺少核验证据，不能清除待核验记录。')
        self.path.unlink()

    def mark_uncertain(self, token: str, reason: str) -> None:
        record = self._read()
        if record.get('token') != token:
            return
        record['uncertain'] = reason
        record['updated_at'] = _now()
        tmp = self.path.with_suffix(self.path.suffix + '.tmp')
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf8')
        tmp.replace(self.path)


class NoPendingJournal:
    """独立回放窗口不读取真实游戏 pending，由 LocalInput 自己管理回执。"""

    def has_pending(self) -> bool:
        return False

    def pending_message(self) -> str:
        return ''

    def assert_clear(self) -> None:
        return None
