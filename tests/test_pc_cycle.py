from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.mail import MailModule
from src.daily_flow.modules.pc_ui import page
from src.daily_flow.modules.reward_ui import (
    CLOSE, ESC, HOME, MAIL, MENU, OVERLAY, PC, ROAM, Profile, Snapshot, Target,
)
from src.daily_flow.modules.roam import RoamModule


class PcCycleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root/'action.json', root/'estate.txt')
        self.task = SimpleNamespace(info_set=lambda *_: None, sleep=lambda _: None)
        self.gateway = ActionGateway(self.task, self.journal)
        self.home = page(HOME)
        self.menu = page(MENU, (Target('mail_entry', (1414, 326)),))
        self.ready = page(MAIL, (Target('mail_all', (380, 980)),), ('all_ready',))
        self.done = page(MAIL, payload=('all_done',))
        self.overlay = Snapshot(OVERLAY, (Target(CLOSE, (960, 910)),))
        self.sent = []

    def mail(self, *screens):
        state = iter(screens)
        self.current = next(state)
        def send(key, _):
            self.sent.append(key)
            self.current = next(state, self.current)
        driver = SimpleNamespace(send=send)
        with WindowLeaseManager().acquire() as lease:
            return MailModule(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, driver, lambda: self.current)

    def test_mail_disabled_after_one_submission(self):
        result = self.mail(self.home, self.menu, self.ready, self.overlay, self.done, self.menu, self.home)
        self.assertEqual(self.sent, [ESC, 'mail_entry', 'mail_all', CLOSE, ESC, ESC])
        self.assertEqual(result.verified_actions, 1)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def test_mail_overlay_is_not_a_receipt(self):
        result = self.mail(self.home, self.menu, self.ready, self.overlay, self.ready)
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertEqual(self.sent.count('mail_all'), 1)
        self.assertTrue(self.journal.has_pending())

    def test_roam_requires_exact_points_and_replaced_active_gift(self):
        before = page(ROAM, payload=(20, (('任务一', 60), ('任务二', 20)), (20,), ()))
        after = page(ROAM, payload=(100, (), (100, 80, 60, 40, 20), ()))
        self.assertTrue(RoamModule.verified(before, after))
        self.assertFalse(RoamModule.verified(before, page(ROAM, payload=(99, (), (20,), ()))))
        self.assertFalse(RoamModule.verified(after, page(ROAM, payload=(100, (), (100,), (80, 60, 40, 20)))))
        self.assertTrue(RoamModule.verified(after, page(ROAM, payload=(100, (), (), (100, 80, 60, 40, 20)))))
