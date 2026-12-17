from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest import TestCase

import numpy as np

from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.phase import CLAIM, ENTRY_KEY, PHASE, PhaseModule, event_verified, menu_entry, read_phase
from src.daily_flow.modules.reward_ui import CLOSE, ESC, HOME, MENU, OVERLAY, Snapshot, Target


def fixture(phase=1, count=2, rows=('地标投资',)):
    targets = (Target(ESC, None), Target(CLAIM, (235, 845))) if rows else (Target(ESC, None),)
    return Snapshot(PHASE, targets, (phase, count, 7, rows))


class PhaseTests(TestCase):
    def test_complete_card_needs_full_progress_label_and_two_counter_reads(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[814:884, 141:332] = 220
        frame[425:442, 370:394, 2] = 200

        def task(*, second='2/7', progress='2/2', button='领取'):
            single = iter(('已完成事件', '1', '2/7', second, progress))
            det = iter(('阶段计划', button, '完成地产投资'))
            return Obj(
                ocr=lambda **_: [Obj(name=next(det), x=155, y=20, width=50, height=16)],
                executor=Obj(ocr_lib=lambda _: Obj(ocr=lambda *_a, **_kw: ([(next(single), .98)],))),
            )
        result = read_phase(frame, task())
        self.assertEqual(result.page, PHASE)
        self.assertEqual(result.payload[:3], (1, 2, 7))
        self.assertIsNotNone(result.target(CLAIM))
        for settings in ({'second':'3/7'}, {'progress':'1/2'}, {'button':'前往'}):
            self.assertEqual(read_phase(frame, task(**settings)), Snapshot())
        frame[814:884, 141:332] = 10
        self.assertEqual(read_phase(frame, task()), Snapshot())

    def test_result_needs_same_phase_counter_increment_and_old_card_gone(self):
        start = fixture(rows=('地标投资', '等级提升'))
        self.assertTrue(event_verified(start, fixture(count=3, rows=('等级提升',))))
        self.assertFalse(event_verified(start, fixture(phase=2, count=3, rows=('等级提升',))))
        self.assertFalse(event_verified(start, fixture(count=4, rows=('等级提升',))))
        self.assertFalse(event_verified(start, fixture(count=3, rows=('地标投资',))))
        self.assertFalse(event_verified(start, fixture(count=3, rows=())))

    def test_reward_gateway_commits_once_and_closes_only_current_overlay(self):
        task = Obj(info_set=lambda *_: None, sleep=lambda *_: None)
        overlay = Snapshot(OVERLAY, (Target(CLOSE, (960, 910)),))
        home = Snapshot(HOME, (Target(ESC, None),))
        for receipt_ok in (True, False):
            with self.subTest(receipt_ok=receipt_ok), TemporaryDirectory() as tmp:
                journal = ActionJournal(Path(tmp)/'daily.json', Path(tmp)/'estate.txt')
                current = fixture()
                sent = []

                def send(key, _):
                    nonlocal current
                    sent.append(key)
                    if key in (CLAIM, CLOSE):
                        self.assertTrue(journal.has_pending())
                    if key == CLAIM:
                        current = overlay
                    elif key == CLOSE:
                        current = fixture(count=3 if receipt_ok else 2, rows=())
                    elif key == ESC:
                        current = home

                with WindowLeaseManager().acquire() as lease:
                    result = PhaseModule().execute(
                        task, lease, ActionGateway(task, journal),
                        Obj(send=send, pending=None), lambda: current)
                    if not receipt_ok:
                        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
                        self.assertEqual(result.verified_actions, 0)
                        PhaseModule().execute(task, lease, ActionGateway(task, journal),
                                              Obj(send=send, pending=None), lambda: current)
                self.assertEqual(sent, [CLAIM, CLOSE, ESC] if receipt_ok else [CLAIM, CLOSE])
                self.assertIs(journal.has_pending(), not receipt_ok)
                if receipt_ok:
                    self.assertEqual(result.verified_actions, 1)
                    self.assertTrue(result.returned_home)

    def test_menu_entry_only_from_exact_identity_and_aligned_text(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        task = Obj(
            ocr=lambda **_: [Obj(name='阶段', x=20, y=9, width=20, height=10),
                             Obj(name='计划', x=52, y=9, width=20, height=10)],
            executor=Obj(ocr_lib=lambda _: Obj(ocr=lambda *_a, **_kw: ([('阶段计划', .98)],))),
        )
        self.assertEqual(menu_entry(frame, task), Target(ENTRY_KEY, (755, 594)))
        task.ocr = lambda **_: [Obj(name='阶段', x=20, y=9, width=20, height=10),
                                Obj(name='计划', x=52, y=28, width=20, height=10)]
        self.assertIsNone(menu_entry(frame, task))

    def test_experiment_can_navigate_from_world_and_does_not_guess_menu_tile(self):
        task = Obj(info_set=lambda *_: None, sleep=lambda *_: None)
        home = Snapshot(HOME, (Target(ESC, None),))
        for seen in (False, True):
            with self.subTest(seen=seen), TemporaryDirectory() as tmp:
                journal = ActionJournal(Path(tmp)/'daily.json', Path(tmp)/'estate.txt')
                current = home
                sent = []
                menu = Snapshot(MENU, (Target(ESC, None), Target(ENTRY_KEY, (786, 600)))
                                if seen else (Target(ESC, None),))

                def send(key, _):
                    nonlocal current
                    sent.append(key)
                    if key == ENTRY_KEY:
                        current = fixture(count=7, rows=())
                    elif key == ESC:
                        current = menu if current == home else home

                with WindowLeaseManager().acquire() as lease:
                    result = PhaseModule().execute(
                        task, lease, ActionGateway(task, journal),
                        Obj(send=send, pending=None), lambda: current)
                self.assertEqual(sent, [ESC, ENTRY_KEY, ESC] if seen else [ESC, ESC])
                self.assertTrue(result.returned_home)
                self.assertFalse(journal.has_pending())
