import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.daily import Word
from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.pc_ui import TODO_TRAINING, page
from src.daily_flow.modules.reward_ui import ESC, HOME, PC, ROAM, Profile, Target
from src.daily_flow.modules.roam import RoamModule, _claims, _footprint_total


def line(name, progress, reward, y, label=None):
    words = [Word(name, .34, (y-32)/1080), Word('进度'+progress, .32, (y+42)/1080),
             Word('+'+str(reward), .695, y/1080)]
    if label:
        words.append(Word(label, .80, y/1080))
    return words


class RoamClaimTest(unittest.TestCase):
    def test_total_recognizes_single_line_only_and_never_guesses_zero(self):
        task = MagicMock()
        engine = task.executor.ocr_lib.return_value
        for rows, total in (
            ([('0', .97)], 0), ([('20', .99)], 20), ([('100', 1.)], 100),
            ([], None), ([('100', .82)], None), ([('0', 1.), ('100', .99)], None),
            ([('1O0', .99)], None), ([('20/100', 1.)], None), ([('1234', 1.)], None),
        ):
            engine.ocr.return_value = [rows]
            self.assertEqual(_footprint_total(self.frame, task), total)
            engine.ocr.assert_called_with(self.frame.__getitem__.return_value, det=False)

    def setUp(self):
        self.frame = MagicMock()
        self.frame.__getitem__.return_value.mean.return_value = 190

    @staticmethod
    def hit(key, x, y, r, b, threshold):
        return next(((1543, cy) for cy in (364, 533) if y < cy < b), None)

    def test_second_claim_text_missing_keeps_both_bonuses(self):
        rows = line('累计消耗150点精力', '150/150', 60, 364, '领取')
        rows += line('释放3次绝技', '3/3', 20, 533)
        claims = _claims(self.frame, rows, self.hit)
        self.assertEqual(claims, [('累计消耗150点精力', 60, (1543, 364)), ('释放3次绝技', 20, (1543, 533))])
        entries = tuple((n, v) for n, v, _ in claims)
        initial = page(ROAM, payload=(20, entries, (20,), ()))
        multiple = page(ROAM, payload=(100, (), (100, 80, 60, 40, 20), ()))
        single = page(ROAM, payload=(80, entries[1:], (80, 60, 40, 20), ()))
        wrong = page(ROAM, payload=(80, ((entries[0][0], 20), entries[1]), (80, 60, 40, 20), ()))
        self.assertTrue(RoamModule.verified(initial, multiple))
        self.assertTrue(RoamModule.verified(initial, single))
        self.assertFalse(RoamModule.verified(initial, wrong))

    def test_uncertain_button_or_progress_has_no_target(self):
        for words in (line('登录游戏', '0/1', 20, 364),
                      line('登录游戏', '1/1', 20, 364, '前往'),
                      line('登录游戏', '1/1', 0, 364),
                      line('登录游戏', '1/1', 20, 364)[1:]):
            self.assertIsNone(_claims(self.frame, words, self.hit))
        ready = line('登录游戏', '1/1', 20, 364, '领取')
        self.assertIsNone(_claims(self.frame, ready, lambda *a, **kw: None))
        self.frame.__getitem__.return_value.mean.return_value = 93
        self.assertIsNone(_claims(self.frame, ready, self.hit))

    def test_resume_from_recognized_roam_pane(self):
        task = SimpleNamespace(info_set=MagicMock(), sleep=lambda _: None)
        before = page(ROAM, (Target('roam_claim', (1540, 360)),),
                      (0, (('登录游戏', 20),), (), ()))
        after = page(ROAM, (Target('footprint_claim', (328, 688)),), (20, (), (20,), ()))
        last = page(ROAM, payload=(20, (), (), (20,)))
        for initial in (before, page(TODO_TRAINING, (Target('roam_tab', (364, 230)),))):
            with TemporaryDirectory() as temp:
                journal = ActionJournal(Path(temp) / 'daily.json', Path(temp) / 'estate.txt')
                screen = initial
                sent = []
                transitions = {'roam_tab': before, 'roam_claim': after,
                               'footprint_claim': last, ESC: page(HOME)}

                def send(key, *_):
                    nonlocal screen
                    if key in ('roam_claim', 'footprint_claim'):
                        self.assertTrue(journal.has_pending())
                    sent.append(key)
                    screen = transitions[key]

                manager = WindowLeaseManager()
                lease = manager.acquire()
                try:
                    result = RoamModule(Profile(execution_scope=PC)).execute(
                        task, lease, ActionGateway(task, journal),
                        SimpleNamespace(send=send, pending=None), lambda: screen)
                finally:
                    lease.release()
                expected = [] if initial == before else ['roam_tab']
                self.assertEqual(sent, [*expected, 'roam_claim', 'footprint_claim', ESC])
                self.assertEqual(result.status, ModuleStatus.PARTIAL)
                self.assertEqual(result.verified_actions, 2)
                self.assertIn('还差 80 足迹', result.note)
                self.assertTrue(result.returned_home)
                self.assertFalse(journal.has_pending())

    def test_duplicate_new_rows_cannot_make_a_receipt(self):
        before = page(ROAM, payload=(0, (('领取甲', 20), ('任务乙', 20)), (), ()))
        duplicated = page(ROAM, payload=(20, (('任务乙', 20), ('任务乙', 20)), (20,), ()))
        self.assertFalse(RoamModule.verified(before, duplicated))
