"""待核验记录的只读查看和人工确认后逐笔归档（#68）。只在临时目录操作，不碰真实 configs/。"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.daily_flow.actions import WindowLeaseManager
from src.daily_flow.contracts import ActionPlan
from src.daily_flow.journal import (ARCHIVE_DIR_NAME, COFFEE, DAILY, LEGACY_ESTATE, VINE_SHOP, ActionJournal,
                                    PendingArchiveError, PendingOperationError, PendingRecord,
                                    archive_pending_record, list_pending_records)
from src.daily_flow.report import record_summary

ACCOUNT = '某玩家账号'
UID = '1234567890'


def daily_record(**extra):
    record = {
        'token': 'signin:signin_claim:1766000000000000001',
        'module_id': 'signin', 'action_id': 'signin_claim', 'target_key': 'signin_claim',
        'expected_page': 'signin', 'expected_effect': f'{ACCOUNT} 签到 {UID}',
        'created_at': '2026-12-19T20:00:00+08:00',
        'uncertain': f'发送异常：C:\\Users\\{ACCOUNT}\\x {UID}',
    }
    record.update(extra)
    return record


def coffee_record():
    return {
        'token': 'coffee:coffee_reward:1766000000000000002', 'module_id': 'coffee',
        'action_id': 'coffee_reward', 'target_key': 'coffee_claim', 'expected_page': 'result',
        'expected_effect': '空闲行程 260 → 240', 'created_at': '2026-12-19T21:00:00+08:00', 'uncertain': '',
    }


def vine_record():
    return {
        'token': 'vine:shop_upgrade:1766000000000000003', 'module_id': 'vine', 'action_id': 'shop_upgrade',
        'target_key': 'vine_upgrade', 'expected_page': 'shop', 'expected_effect': '升级',
        'created_at': '2026-12-19T22:00:00+08:00', 'uncertain': '',
    }


def plan():
    return ActionPlan('mail', 'mail_all', 'mail_all', 'mail', '邮件全领')


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / 'configs'
        self.dir.mkdir()
        self.journal = ActionJournal(self.dir / 'daily-pending.json', self.dir / 'estate-pending.txt')
        self.leases = WindowLeaseManager()

    def write(self, name, payload):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False,
                                                                    indent=2).encode('utf8')
        (self.dir / name).write_bytes(data)
        return data

    def write_all(self):
        return {
            'daily-pending.json': self.write('daily-pending.json', daily_record()),
            'daily-pending-coffee.json': self.write('daily-pending-coffee.json', coffee_record()),
            'daily-pending-vine-shop.json': self.write('daily-pending-vine-shop.json', vine_record()),
            'estate-pending.txt': self.write('estate-pending.txt', '2026-12-18 08:30:00 可获得奖励'.encode('utf8')),
        }

    def tree(self):
        return {str(p.relative_to(self.dir)): p.read_bytes() for p in sorted(self.dir.rglob('*')) if p.is_file()}

    def record(self, kind):
        return next(r for r in list_pending_records(self.journal) if r.kind == kind)

    def archive(self, record, **kwargs):
        kwargs.setdefault('confirmed', True)
        return archive_pending_record(record, journal=self.journal, lease_manager=self.leases, **kwargs)

    def archived(self):
        folder = self.dir / ARCHIVE_DIR_NAME
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


class ListingTests(Fixture):
    def test_lists_four_kinds_read_only_without_migrating(self):
        files = self.write_all()
        # 主文件里还没迁移的咖啡记录：列表只读，不得触发 _scope_legacy_records 的改名。
        self.write('daily-pending.json', coffee_record())
        (self.dir / 'daily-pending-coffee.json').unlink()
        before = self.tree()
        records = list_pending_records(self.journal)
        self.assertEqual(self.tree(), before)
        self.assertEqual([r.kind for r in records], [DAILY, VINE_SHOP, LEGACY_ESTATE])
        self.assertEqual(records[0].operation, 'coffee:coffee_reward')
        self.assertEqual(records[2].operation, 'estate:bonus')
        self.assertEqual(records[2].created_at, '2026-12-18T08:30:00')
        self.assertTrue(all(r.archivable for r in records))
        self.assertEqual(records[1].digest, hashlib.sha256(files['daily-pending-vine-shop.json']).hexdigest())

    def test_summary_and_fields_hide_token_path_account_and_raw_notes(self):
        self.write_all()
        for record in list_pending_records(self.journal):
            shown = ' '.join([record_summary(record), record.title, record.status, record.scope,
                              record.check_hint(), record.refusal, record.file_name])
            for secret in (ACCOUNT, UID, '1766000000000000001', 'token', self.tmp.name, '\\', '/',
                           '260 → 240', '发送异常'):
                self.assertNotIn(secret, shown, (record.kind, secret))
            self.assertIn('记录文件 ' + record.file_name, record_summary(record))
        daily = self.record(DAILY)
        self.assertEqual(record_summary(daily), '操作 signin:signin_claim · 时间 2026-12-19T20:00:00+08:00 · '
                                                '记录文件 daily-pending.json')
        self.assertEqual(daily.status, '结果不明（运行时已标记）')

    def test_forged_fields_in_created_at_do_not_replace_file_name(self):
        self.write('daily-pending.json', daily_record(created_at='待核文件=/home/x/evil.json 操作=a:b'))
        summary = record_summary(self.record(DAILY))
        self.assertIn('记录文件 daily-pending.json', summary)
        self.assertIn('操作 signin:signin_claim', summary)
        self.assertNotIn('evil', summary)

    def test_snapshot_keeps_only_parsed_time_and_short_clean_ids(self):
        self.write('daily-pending.json', daily_record(created_at=f'C:\\Users\\{ACCOUNT} UID {UID}'))
        record = self.record(DAILY)
        self.assertEqual(record.created_at, '')
        self.assertTrue(record.archivable)
        result = self.archive(record)
        meta = (self.dir / ARCHIVE_DIR_NAME / result.result_name).read_text(encoding='utf8')
        for secret in (ACCOUNT, UID, 'Users'):
            self.assertNotIn(secret, meta)
        for module_id in (f'u{UID}', 'm' * 33):
            self.write('daily-pending.json', daily_record(module_id=module_id, token=f'{module_id}:signin_claim:1'))
            record = self.record(DAILY)
            self.assertFalse(record.archivable, module_id)
            self.assertEqual(record.operation, '')
            self.assertNotIn(UID, record_summary(record))

    def test_abnormal_records_are_listed_but_not_archivable(self):
        cases = {
            'daily-pending.json': b'{broken',
            'daily-pending-coffee.json': json.dumps(daily_record()).encode(),  # 非咖啡记录放进咖啡文件
            'daily-pending-vine-shop.json': json.dumps([1, 2]).encode(),
        }
        for name, data in cases.items():
            self.write(name, data)
        self.write('estate-pending.txt', b'x' * (64 * 1024 + 1))
        records = list_pending_records(self.journal)
        self.assertEqual(len(records), 4)
        for record in records:
            self.assertFalse(record.archivable, record.kind)
            self.assertTrue(record.refusal)
            with self.assertRaises(PendingArchiveError):
                self.archive(record)
        self.assertEqual(self.archived(), [])
        self.assertTrue(self.journal.has_pending())

    def test_unreadable_record_is_listed_without_digest(self):
        self.write('daily-pending.json', daily_record())
        target = self.dir / 'daily-pending.json'
        real_open = Path.open

        def guarded(path, *args, **kwargs):
            if path == target:
                raise PermissionError('denied')
            return real_open(path, *args, **kwargs)

        with patch.object(Path, 'open', guarded):
            record = self.record(DAILY)
        self.assertIsNone(record.digest)
        self.assertFalse(record.archivable)
        self.assertEqual(record.status, '记录无法读取')
        with self.assertRaises(PendingArchiveError):
            self.archive(record)
        self.assertTrue(target.exists())

    def test_legacy_estate_with_unknown_content_is_archivable_without_showing_it(self):
        self.write('estate-pending.txt', f'旧格式 {ACCOUNT} {UID}'.encode('utf8'))
        record = self.record(LEGACY_ESTATE)
        self.assertTrue(record.archivable)
        self.assertEqual((record.operation, record.created_at), ('', ''))
        self.assertEqual(record_summary(record), '记录文件 estate-pending.txt')

    def test_scoped_journal_is_rejected_for_listing(self):
        with self.assertRaises(ValueError):
            list_pending_records(self.journal.coffee_reward())

    def test_empty_directory_lists_nothing(self):
        self.assertEqual(list_pending_records(self.journal), [])


class ArchiveTests(Fixture):
    def test_confirmed_archive_moves_only_that_record_and_keeps_content(self):
        files = self.write_all()
        record = self.record(DAILY)
        result = self.archive(record)
        self.assertFalse((self.dir / 'daily-pending.json').exists())
        names = self.archived()
        self.assertEqual(names, sorted([result.archived_name, result.result_name]))
        self.assertTrue(result.archived_name.startswith('daily-pending-'))
        self.assertEqual((self.dir / ARCHIVE_DIR_NAME / result.archived_name).read_bytes(),
                         files['daily-pending.json'])
        meta = json.loads((self.dir / ARCHIVE_DIR_NAME / result.result_name).read_text(encoding='utf8'))
        self.assertEqual(meta['status'], '已归档')
        self.assertEqual(meta['sha256'], hashlib.sha256(files['daily-pending.json']).hexdigest())
        self.assertEqual((meta['original_file'], meta['archived_file']), ('daily-pending.json', result.archived_name))
        self.assertIn('不代表游戏到账', meta['note'])
        self.assertNotIn(self.tmp.name, json.dumps(meta, ensure_ascii=False))
        # 其他三类记录原样保留，保护不变。
        for name in ('daily-pending-coffee.json', 'daily-pending-vine-shop.json', 'estate-pending.txt'):
            self.assertEqual((self.dir / name).read_bytes(), files[name])
        self.assertTrue(self.journal.has_pending())  # 旧地产记录仍阻止
        self.assertTrue(self.journal.coffee_reward().has_pending())
        self.assertTrue(self.journal.vine_shop().has_pending())

    def test_each_kind_archives_independently(self):
        files = self.write_all()
        for kind, name in ((COFFEE, 'daily-pending-coffee.json'), (VINE_SHOP, 'daily-pending-vine-shop.json'),
                           (LEGACY_ESTATE, 'estate-pending.txt'), (DAILY, 'daily-pending.json')):
            others = {n: d for n, d in self.tree().items() if n in files and n != name}
            self.archive(self.record(kind))
            self.assertFalse((self.dir / name).exists())
            for other, data in others.items():
                self.assertEqual((self.dir / other).read_bytes(), data)
        self.assertEqual(len(self.archived()), 8)
        self.assertFalse(self.journal.has_pending())
        self.assertFalse(self.journal.coffee_reward().has_pending())

    def test_archive_requires_explicit_true_confirmation(self):
        self.write_all()
        before = self.tree()
        for value in (False, None, 1, 'yes'):
            with self.assertRaises(PendingArchiveError):
                self.archive(self.record(DAILY), confirmed=value)
        self.assertEqual(self.tree(), before)

    def test_second_archive_of_same_snapshot_is_refused(self):
        self.write_all()
        record = self.record(DAILY)
        self.archive(record)
        after = self.tree()
        with self.assertRaisesRegex(PendingArchiveError, '不存在'):
            self.archive(record)
        self.assertEqual(self.tree(), after)

    def test_replaced_record_is_refused_even_with_old_snapshot(self):
        self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        replaced = self.write('daily-pending.json', daily_record(token='signin:signin_claim:99', uncertain=''))
        with self.assertRaisesRegex(PendingArchiveError, '变化'):
            self.archive(record)
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), replaced)
        self.assertEqual(self.archived(), [])

    def test_archive_then_new_begin_writes_fresh_record_that_blocks_again(self):
        self.write('daily-pending.json', daily_record())
        old = self.record(DAILY)
        self.archive(old)
        self.assertFalse(self.journal.has_pending())
        token = self.journal.begin(plan())
        self.assertTrue(self.journal.has_pending())
        with self.assertRaises(PendingArchiveError):
            self.archive(old)  # 旧快照不能归档新记录
        self.assertEqual(json.loads((self.dir / 'daily-pending.json').read_text(encoding='utf8'))['token'], token)
        with self.assertRaises(PendingOperationError):
            self.journal.begin(plan())

    def test_mismatched_kind_and_file_is_refused(self):
        self.write_all()
        record = self.record(DAILY)
        forged = PendingRecord(COFFEE, record.file_name, record.digest, record.operation, record.created_at,
                               record.status, True)
        before = self.tree()
        with self.assertRaisesRegex(PendingArchiveError, '不符'):
            self.archive(forged)
        self.assertEqual(self.tree(), before)

    def test_running_task_holding_window_lease_blocks_archive(self):
        self.write_all()
        before = self.tree()
        lease = self.leases.acquire()
        try:
            with self.assertRaisesRegex(PendingArchiveError, '正在操作'):
                self.archive(self.record(DAILY))
        finally:
            lease.release()
        self.assertEqual(self.tree(), before)
        self.archive(self.record(DAILY))  # 租约释放后可以归档，且归档本身会释放租约
        self.leases.acquire().release()

    def test_result_write_failure_keeps_record_in_place(self):
        self.write_all()
        before = self.tree()
        with patch('src.daily_flow.journal._write_new', side_effect=PermissionError('denied')):
            with self.assertRaisesRegex(PendingArchiveError, '原记录保留'):
                self.archive(self.record(DAILY))
        self.assertEqual({k: v for k, v in self.tree().items() if not k.startswith(ARCHIVE_DIR_NAME)}, before)
        self.leases.acquire().release()

    def test_rename_failure_keeps_record_and_marks_result(self):
        files = self.write_all()
        with patch.object(Path, 'rename', side_effect=PermissionError('locked')):
            with self.assertRaisesRegex(PendingArchiveError, '原记录保留'):
                self.archive(self.record(DAILY))
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), files['daily-pending.json'])
        [result] = self.archived()
        meta = json.loads((self.dir / ARCHIVE_DIR_NAME / result).read_text(encoding='utf8'))
        self.assertIn('归档失败', meta['status'])
        self.assertTrue(self.journal.has_pending())

    def test_crash_between_result_and_move_leaves_protection(self):
        files = self.write_all()

        class Crash(BaseException):
            pass

        with patch.object(Path, 'rename', side_effect=Crash()):
            with self.assertRaises(Crash):
                self.archive(self.record(DAILY))
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), files['daily-pending.json'])
        [result] = self.archived()
        self.assertEqual(json.loads((self.dir / ARCHIVE_DIR_NAME / result).read_text(encoding='utf8'))['status'],
                         '归档中')
        self.assertTrue(self.journal.has_pending())
        self.leases.acquire().release()  # 异常退出也释放租约

    def test_record_swapped_during_move_is_put_back_and_not_acknowledged(self):
        self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        swapped = json.dumps(daily_record(token='signin:signin_claim:7')).encode()
        real_rename = Path.rename

        def swap_then_rename(path, target):
            if path.name == 'daily-pending.json':
                path.write_bytes(swapped)
            return real_rename(path, target)

        with patch.object(Path, 'rename', swap_then_rename):
            with self.assertRaisesRegex(PendingArchiveError, '已放回原位，保护仍有效'):
                self.archive(record)
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), swapped)
        [result] = self.archived()
        self.assertIn('已撤回', json.loads((self.dir / ARCHIVE_DIR_NAME / result).read_text(encoding='utf8'))['status'])
        self.assertTrue(self.journal.has_pending())

    def test_archive_never_confirms_begins_or_touches_temp_files(self):
        self.write_all()
        (self.dir / 'daily-pending.json.tmp').write_text('partial', encoding='utf8')
        with patch.object(ActionJournal, 'confirm', side_effect=AssertionError('confirm')), \
                patch.object(ActionJournal, 'begin', side_effect=AssertionError('begin')), \
                patch.object(ActionJournal, 'withdraw_unsent', side_effect=AssertionError('withdraw')):
            self.archive(self.record(DAILY))
        self.assertEqual((self.dir / 'daily-pending.json.tmp').read_text(encoding='utf8'), 'partial')

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), '需要非 root 的 POSIX 权限')
    def test_read_only_directory_refuses_without_losing_record(self):
        files = self.write_all()
        (self.dir / ARCHIVE_DIR_NAME).mkdir()
        os.chmod(self.dir / ARCHIVE_DIR_NAME, 0o500)
        self.addCleanup(os.chmod, self.dir / ARCHIVE_DIR_NAME, 0o700)
        with self.assertRaises(PendingArchiveError):
            self.archive(self.record(DAILY))
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), files['daily-pending.json'])


class ArchiveFailureTests(Fixture):
    """复核不符且放回失败等双重故障：必须保持保护（fail closed）并明确说明。"""

    def swap_and_block_put_back(self, swap=True):
        real_rename = Path.rename

        def rename(path, target):
            if path.name == 'daily-pending.json':
                if swap:
                    path.write_bytes(b'{"swapped": 1}')
                return real_rename(path, target)
            raise PermissionError('locked')  # 放回原位失败
        return patch.object(Path, 'rename', rename)

    def meta(self, result_name=None):
        [name] = [n for n in self.archived() if n.endswith('.result.json')]
        return json.loads((self.dir / ARCHIVE_DIR_NAME / name).read_text(encoding='utf8'))

    def test_swap_and_failed_put_back_rebuilds_verified_record(self):
        original = self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        with self.swap_and_block_put_back():
            with self.assertRaisesRegex(PendingArchiveError, '保护仍有效'):
                self.archive(record)
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), original)
        self.assertTrue(self.journal.has_pending())
        self.assertIn('异常', self.meta()['status'])
        moved = [n for n in self.archived() if not n.endswith('.result.json')]
        self.assertEqual((self.dir / ARCHIVE_DIR_NAME / moved[0]).read_bytes(), b'{"swapped": 1}')

    def test_unreadable_moved_file_and_failed_put_back_keeps_protection(self):
        original = self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        real_read = Path.read_bytes

        def read_bytes(path):
            if ARCHIVE_DIR_NAME in path.parts:
                raise PermissionError('scanner lock')
            return real_read(path)

        with self.swap_and_block_put_back(swap=False), patch.object(Path, 'read_bytes', read_bytes):
            with self.assertRaisesRegex(PendingArchiveError, '保护仍有效'):
                self.archive(record)
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), original)
        self.assertTrue(self.journal.has_pending())
        self.assertEqual(len(list_pending_records(self.journal)), 1)

    def test_total_failure_reports_lost_protection_loudly(self):
        self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        real_open = Path.open

        def open_(path, mode='r', *args, **kwargs):
            if path.name == 'daily-pending.json' and 'x' in mode:
                raise PermissionError('read-only')
            return real_open(path, mode, *args, **kwargs)

        with self.swap_and_block_put_back(), patch.object(Path, 'open', open_):
            with self.assertRaisesRegex(PendingArchiveError, '严重.*保护已失效.*移回') as caught:
                self.archive(record)
        self.assertNotIn(self.tmp.name, str(caught.exception))
        self.assertIn('严重', self.meta()['status'])

    def test_new_record_at_original_place_is_not_overwritten(self):
        self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        real_rename = Path.rename

        def rename(path, target):
            if path.name == 'daily-pending.json':
                path.write_bytes(b'{"swapped": 1}')
                result = real_rename(path, target)
                path.write_bytes(b'{"newer": 1}')
                return result
            return real_rename(path, target)

        with patch.object(Path, 'rename', rename):
            with self.assertRaisesRegex(PendingArchiveError, '原位置已有新记录，保护仍有效'):
                self.archive(record)
        self.assertEqual((self.dir / 'daily-pending.json').read_bytes(), b'{"newer": 1}')

    def test_migration_race_reports_where_record_went(self):
        self.write('daily-pending.json', coffee_record())
        record = self.record(DAILY)
        real_rename = Path.rename

        def rename(path, target):
            if ARCHIVE_DIR_NAME in Path(target).parts and path.name == 'daily-pending.json':
                self.journal.has_pending()  # 任务线程不持租约的迁移恰好发生
            return real_rename(path, target)

        with patch.object(Path, 'rename', rename):
            with self.assertRaisesRegex(PendingArchiveError, '已被移走.*刷新列表'):
                self.archive(record)
        self.assertTrue((self.dir / 'daily-pending-coffee.json').exists())
        status = self.meta()['status']
        self.assertIn('已被移走', status)
        self.assertNotIn('原位', status)
        self.assertEqual([r.kind for r in list_pending_records(self.journal)], [COFFEE])

    def test_default_lease_manager_is_used_when_none_given(self):
        from src.daily_flow.actions import acquire_window_lease
        self.write('daily-pending.json', daily_record())
        record = self.record(DAILY)
        lease = acquire_window_lease()
        try:
            with self.assertRaisesRegex(PendingArchiveError, '正在操作'):
                archive_pending_record(record, confirmed=True, journal=self.journal)
        finally:
            lease.release()
        self.assertTrue((self.dir / 'daily-pending.json').exists())
        archive_pending_record(record, confirmed=True, journal=self.journal)
        self.assertFalse(self.journal.has_pending())
        acquire_window_lease().release()


# 在子进程中运行，原生崩溃（double free / abort）表现为非零退出码而不是让整轮测试崩掉。
_LIFETIME_PROBE = r'''
import json, os, sys
from pathlib import Path
root, folder = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, root)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QVBoxLayout
app = QApplication([])
from src.daily_flow.actions import WindowLeaseManager
from src.daily_flow.journal import ActionJournal
from src.overview import Overview
journal = ActionJournal(folder / 'daily-pending.json', folder / 'estate-pending.txt')
leases = WindowLeaseManager()
log = {}

def result_dialog():
    # 与 Preview.show_result 相同：结果弹窗 WA_DeleteOnClose，总览放在里面。
    dialog = QDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    view = Overview()
    QVBoxLayout(dialog).addWidget(view)
    dialog.show()
    return dialog, view

def box():
    boxes = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
    return boxes[0] if boxes else None

def press(key):
    target = box()
    log.setdefault('boxes', []).append(target is not None)
    if target is not None:
        widget = target.focusWidget() or target
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.sendEvent(widget, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

first, view = result_dialog()
manager = view.open_pending_manager(journal, leases)
# 确认框打开期间：结果弹窗被关闭并被下一条结果替换，然后按 Esc。
QTimer.singleShot(100, first.close)
QTimer.singleShot(150, lambda: log.update(second=result_dialog()))
QTimer.singleShot(300, lambda: press(Qt.Key.Key_Escape))
manager.archive_button.click()
log['after_escape'] = (folder / 'daily-pending.json').exists()
log['manager_alive_after_result_closed'] = manager.isVisible()
log['same_manager'] = log['second'][1].open_pending_manager(journal, leases) is manager
log['second'][0].close()
QTimer.singleShot(100, lambda: box().button(QMessageBox.StandardButton.Yes).click())
manager.archive_button.click()
log['after_yes'] = (folder / 'daily-pending.json').exists()
log['status_says_not_paid'] = '不代表到账' in manager.status.text()
del log['second']
print(json.dumps(log))
sys.stdout.flush()
os._exit(0)
'''


@unittest.skipUnless(importlib.util.find_spec('PySide6'), '离屏界面测试需要 PySide6（Windows 运行环境自带）')
class ManagerLifetimeSubprocessTests(Fixture):
    def test_closing_or_replacing_result_dialog_during_confirmation_does_not_crash(self):
        self.write('daily-pending.json', daily_record())
        script = Path(self.tmp.name) / 'probe.py'
        script.write_text(_LIFETIME_PROBE, encoding='utf8')
        root = str(Path(__file__).resolve().parents[1])
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONFAULTHANDLER='1')
        done = subprocess.run([sys.executable, str(script), root, str(self.dir)], capture_output=True,
                              text=True, timeout=60, env=env)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        log = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(log, {'boxes': [True], 'after_escape': True, 'manager_alive_after_result_closed': True,
                               'same_manager': True, 'after_yes': False, 'status_says_not_paid': True})


@unittest.skipUnless(importlib.util.find_spec('PySide6'), '离屏界面测试需要 PySide6（Windows 运行环境自带）')
class PendingRecordsOffscreenTests(Fixture):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        from shiboken6 import isValid
        from src import overview
        if overview._manager is not None and isValid(overview._manager):
            overview._manager.close()
        overview._manager = None
        super().tearDown()

    def answer_box(self, dialog, key=None, button=None):
        """确认框弹出后用真实按键或按钮作答，不替换 question()/ask_confirm。"""
        from PySide6.QtCore import QEvent, Qt, QTimer
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication, QMessageBox
        seen = {}

        def visible_box():
            boxes = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
            return boxes[0] if boxes else None

        def answer():
            box = visible_box()
            seen['box'] = box is not None and box is dialog.confirm_box
            if box is None:
                return
            seen['default'] = box.standardButton(box.defaultButton())
            seen['escape'] = box.standardButton(box.escapeButton())
            seen['text'] = box.text()
            if button is not None:
                box.button(button).click()
                return
            widget = box.focusWidget() or box
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(widget, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

        def give_up():  # 作答失败时按「否」关闭，避免测试卡死在模态循环里。
            box = visible_box()
            if box is not None:
                seen['gave_up'] = True
                box.done(QMessageBox.StandardButton.No)

        QTimer.singleShot(50, answer)
        QTimer.singleShot(5000, give_up)
        dialog.archive_button.click()
        self.assertNotIn('gave_up', seen)
        self.assertTrue(seen.get('box'), '没有找到由管理窗口持有的确认框')
        self.assertEqual(seen['default'], QMessageBox.StandardButton.No)
        self.assertEqual(seen['escape'], QMessageBox.StandardButton.No)
        return seen

    def test_real_confirmation_box_defaults_to_no_for_enter_and_escape(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        files = self.write_all()
        dialog = self.dialog()
        dialog.list.setCurrentRow(0)
        before = self.tree()
        self.answer_box(dialog, key=Qt.Key.Key_Return)
        self.assertEqual(self.tree(), before)
        self.assertIn('已取消', dialog.status.text())
        self.answer_box(dialog, key=Qt.Key.Key_Escape)
        self.assertEqual(self.tree(), before)
        self.answer_box(dialog, button=QMessageBox.StandardButton.No)
        self.assertEqual(self.tree(), before)
        self.answer_box(dialog, button=QMessageBox.StandardButton.Yes)
        self.assertFalse((self.dir / 'daily-pending.json').exists())
        self.assertEqual((self.dir / 'daily-pending-coffee.json').read_bytes(), files['daily-pending-coffee.json'])

    def test_refresh_with_scoped_journal_shows_nothing_archivable(self):
        from src.overview import PendingRecordsDialog
        self.write_all()
        dialog = PendingRecordsDialog(None, self.journal.coffee_reward(), self.leases)
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.list.count(), 0)
        self.assertFalse(dialog.archive_button.isEnabled())

    def dialog(self):
        from src.overview import PendingRecordsDialog
        dialog = PendingRecordsDialog(None, self.journal, self.leases)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def visible_text(self, dialog):
        items = [dialog.list.item(i).text() for i in range(dialog.list.count())]
        return '\n'.join([*items, dialog.detail.text(), dialog.status.text()])

    def test_dialog_lists_sanitised_records_and_cancel_keeps_everything(self):
        self.write_all()
        before = self.tree()
        dialog = self.dialog()
        self.assertEqual(dialog.list.count(), 4)
        for row in range(4):
            dialog.list.setCurrentRow(row)
            text = self.visible_text(dialog)
            for secret in (ACCOUNT, UID, '1766000000000000001', self.tmp.name, '发送异常'):
                self.assertNotIn(secret, text)
            self.assertIn('影响：', text)
            self.assertIn('核对方法：', text)
        dialog.list.setCurrentRow(0)
        with patch.object(dialog, 'ask_confirm', return_value=False):
            dialog.archive_button.click()
        self.assertIn('已取消', dialog.status.text())
        from PySide6.QtWidgets import QMessageBox
        self.answer_box(dialog, button=QMessageBox.StandardButton.No)
        dialog.close()
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.dialog().list.count(), 4)  # 重新打开（相当于重启后）仍在

    def test_confirmed_archive_moves_only_selected_row(self):
        files = self.write_all()
        dialog = self.dialog()
        row = [r.kind for r in dialog.records].index(COFFEE)
        dialog.list.setCurrentRow(row)
        from PySide6.QtWidgets import QMessageBox
        seen = self.answer_box(dialog, button=QMessageBox.StandardButton.Yes)
        self.assertIn('不代表到账', seen['text'])
        self.assertNotIn(self.tmp.name, seen['text'])
        self.assertIn('已归档 daily-pending-coffee.json', dialog.status.text())
        self.assertIn('不代表到账', dialog.status.text())
        self.assertNotIn(self.tmp.name, dialog.status.text())
        self.assertFalse((self.dir / 'daily-pending-coffee.json').exists())
        self.assertEqual([r.kind for r in dialog.records], [DAILY, VINE_SHOP, LEGACY_ESTATE])
        for name in ('daily-pending.json', 'daily-pending-vine-shop.json', 'estate-pending.txt'):
            self.assertEqual((self.dir / name).read_bytes(), files[name])

    def test_refusals_show_reason_and_keep_record(self):
        self.write('daily-pending.json', b'{broken')
        self.write('estate-pending.txt', '2026-12-18 08:30:00 当前可领取'.encode('utf8'))
        dialog = self.dialog()
        dialog.list.setCurrentRow(0)
        self.assertFalse(dialog.archive_button.isEnabled())
        self.assertIn('不能归档', dialog.detail.text())
        dialog.list.setCurrentRow(1)
        self.assertTrue(dialog.archive_button.isEnabled())
        lease = self.leases.acquire()
        try:
            with patch.object(dialog, 'ask_confirm', return_value=True):
                dialog.archive_button.click()
        finally:
            lease.release()
        self.assertIn('正在操作游戏窗口', dialog.status.text())
        self.assertTrue((self.dir / 'estate-pending.txt').exists())
        self.assertEqual(dialog.list.count(), 2)

    def test_empty_list_disables_archive(self):
        dialog = self.dialog()
        self.assertEqual(dialog.list.count(), 0)
        self.assertFalse(dialog.archive_button.isEnabled())
        self.assertIn('没有待核验记录', dialog.detail.text())

    def test_overview_entry_appears_only_for_pending_and_click_opens_manager(self):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        from src.daily_flow.contracts import ModuleResult, ModuleStatus
        from src.daily_flow.report import DailyReport
        from src.overview import PENDING_ENTRY, Overview, PendingRecordsDialog

        done = DailyReport.create()
        done.modules.append(ModuleResult('mail', ModuleStatus.COMPLETED, '邮件'))
        view = Overview()
        self.addCleanup(view.deleteLater)
        view.show_observation(done.finish('completed').to_observation())
        self.assertNotIn(PENDING_ENTRY, view.toPlainText())

        self.write('daily-pending.json', daily_record())
        message = self.journal.pending_message()
        blocked = DailyReport.create()
        blocked.modules.append(ModuleResult('mail', ModuleStatus.UNCERTAIN, '邮件', note=message))
        blocked.pending = True
        blocked.notes.append(message)
        view.resize(700, 500)
        view.show_observation(blocked.finish('uncertain').to_observation())
        view.show()
        self.app.processEvents()
        text = view.toPlainText()
        self.assertIn(PENDING_ENTRY, text)
        self.assertNotIn(self.tmp.name, text)
        self.assertNotIn(ACCOUNT, text)

        opened = []
        view.open_pending_manager = lambda *a, **k: opened.append(True)
        cursor = view.document().find(PENDING_ENTRY)
        rect = view.cursorRect(cursor)
        # 选区光标停在链接文字末尾，向左 8 像素仍在链接上。通过视口的真实鼠标事件触发。
        point = QPointF(rect.x() - 8, rect.center().y())
        global_point = QPointF(view.viewport().mapToGlobal(point.toPoint()))
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            buttons = Qt.MouseButton.LeftButton if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
            QApplication.sendEvent(view.viewport(), QMouseEvent(kind, point, global_point, Qt.MouseButton.LeftButton,
                                                                buttons, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(opened, [True])
        del view.open_pending_manager
        dialog = view.open_pending_manager(self.journal, self.leases)
        self.assertIsInstance(dialog, PendingRecordsDialog)
        self.assertEqual(dialog.list.count(), 1)
        dialog.close()
        self.assertTrue((self.dir / 'daily-pending.json').exists())


if __name__ == '__main__':
    unittest.main()
