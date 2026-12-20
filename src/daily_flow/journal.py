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


# begin 写入的完整字段；多一个（如 updated_at、overlay_close_attempted）或少一个都不撤销。
_UNSENT_FIELDS = frozenset({'token', 'module_id', 'action_id', 'target_key', 'expected_page',
                            'expected_effect', 'created_at', 'uncertain'})


class ActionJournal:
    """单文件 pending 记录；兼容旧的 estate-pending.txt，不自动清理它。"""

    def __init__(self, path: Path | str = DEFAULT_PENDING_PATH,
                 legacy_path: Path | str = LEGACY_ESTATE_PENDING_PATH, *,
                 _local_vine=False, _local_coffee=False):
        self.path = Path(path)
        self.legacy_path = Path(legacy_path)
        self._local_vine = _local_vine
        self._local_coffee = _local_coffee

    def vine_shop(self):
        if self._local_vine:
            return self
        self._scope_legacy_records()
        return ActionJournal(self.path.with_name(self.path.stem + '-vine-shop.json'),
                             self.legacy_path, _local_vine=True)

    def coffee_reward(self):
        if self._local_coffee:
            return self
        self._scope_legacy_records()
        return ActionJournal(self.path.with_name(self.path.stem + '-coffee.json'),
                             self.legacy_path, _local_coffee=True)

    @staticmethod
    def _is_vine_shop_record(record):
        return (isinstance(record, dict) and record.get('module_id') == 'vine'
                and record.get('expected_page') == 'shop'
                and (record.get('action_id'),record.get('target_key')) in (
                    ('shop_upgrade','vine_upgrade'),('shop_sell','vine_sell'))
                and isinstance(record.get('token'), str)
                and record['token'].startswith('vine:'+record['action_id']+':'))

    @staticmethod
    def _is_coffee_reward_record(record):
        return (isinstance(record, dict) and record.get('module_id') == 'coffee'
                and record.get('action_id') == 'coffee_reward'
                and record.get('expected_page') == 'result'
                and record.get('target_key') == 'coffee_claim'
                and isinstance(record.get('token'), str)
                and record['token'].startswith('coffee:coffee_reward:'))

    def _scope_legacy_records(self):
        # 只迁移明确属于局内红藤商店或咖啡 20 行程领奖的既有记录，原样保留不清除、不归档。
        # 其他消费、损坏或未知记录不迁移，仍阻断全局自动输入。
        if self._local_vine or self._local_coffee or not self.path.is_file():
            return
        try:
            record = self._read()
        except PendingOperationError:
            return
        target = None
        if self._is_vine_shop_record(record):
            target = self.path.with_name(self.path.stem + '-vine-shop.json')
        elif self._is_coffee_reward_record(record):
            target = self.path.with_name(self.path.stem + '-coffee.json')
        if target is None or target.exists():
            return
        try:
            self.path.rename(target)
        except OSError:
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
        self._scope_legacy_records()
        return self.path.exists() or self.legacy_path.exists()

    def _format_pending_detail(self) -> str:
        try:
            record = self._read()
        except PendingOperationError:
            return f'记录文件 {self.path} 无法读取或已损坏'
        if not isinstance(record, dict):
            return f'记录文件 {self.path} 格式异常'
        parts = []
        module_id = record.get('module_id')
        action_id = record.get('action_id')
        if module_id or action_id:
            parts.append(f'操作={module_id}:{action_id}')
        effect = record.get('expected_effect')
        if effect:
            parts.append(f'预期={effect}')
        uncertain = record.get('uncertain')
        parts.append(f'状态={uncertain or "已提交待核验"}')
        created = record.get('created_at')
        if created:
            parts.append(f'时间={created}')
        parts.append(f'待核文件={self.path}（非日志，清空日志无效）')
        return '；'.join(parts)

    def pending_message(self) -> str:
        self._scope_legacy_records()
        if self.legacy_path.exists():
            return '存在旧的 estate-pending.txt，禁止新的自动输入；请先人工核对并归档。'
        if self.path.exists():
            detail = self._format_pending_detail()
            if self._local_coffee:
                return (f'存在未核验的咖啡工坊 20 行程领奖记录，已锁定咖啡新的付费领奖（不影响免费刷关或其他任务；'
                        f'进入新局或关卡列表不会自动解除，请人工核对）：{detail}')
            return f'存在未核验的日常操作记录，禁止新的自动输入；请先人工核对（{detail}）。'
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

    def withdraw_unsent(self, token: str) -> bool:
        """撤销本次 begin 写入、且调用方能证明从未交给输入驱动的记录。

        不是到账确认：只删除字段与 begin 写入的完全一致、token 相同、未标为结果不明、
        没有续步或后续状态的记录。校验不符（记录不存在、损坏、被替换、字段不全或带后续状态）
        返回 False 并原样保留；读写文件出错时抛出 OSError（存储异常），记录同样保留。
        从不触碰旧版地产记录。
        """
        if not token:
            return False
        try:
            text = self.path.read_text(encoding='utf8')
        except FileNotFoundError:
            return False
        try:
            record = json.loads(text)
        except ValueError:
            return False
        if (not isinstance(record, dict) or set(record) != _UNSENT_FIELDS
                or record.get('token') != token or record.get('uncertain') != ''):
            return False
        self.path.unlink()
        return True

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
