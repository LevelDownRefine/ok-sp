from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.journal import ActionJournal
from src.daily_flow.modules.mail import MailModule
from src.daily_flow.modules.pc_ui import page, read_pc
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

    def test_home_uses_esc_for_both_toolbar_states(self):
        frame = SimpleNamespace(shape=(1080, 1920, 3))
        hits = {'hud_h'}

        def find(_, features, spec, threshold):
            return (1, 1) if spec.name.removeprefix('sp_auto_') in hits else None

        module = 'src.daily_flow.modules.pc_ui'
        with patch(module+'.unique_hit', find), patch(module+'._estate_home') as confirm:
            for third in ('hud_tab', 'hud_j'):
                for icon in ('hud_alt', 'hud_esc'):
                    hits.update((third, icon))
                    for mode, blocker in (('signin', 'events_anchor'), ('mail', 'mail_anchor'), ('roam', 'roam')):
                        self.assertEqual(read_pc(frame, self.task, None, mode), self.home)
                        hits.add(blocker)
                        self.assertEqual(read_pc(frame, self.task, None, mode), Snapshot())
                        hits.remove(blocker)
                    hits.difference_update((third, icon))
            confirm.assert_not_called()
            hits.add('hud_alt')
            confirm.return_value = True
            self.assertEqual(read_pc(frame, self.task, None, 'mail'), self.home)
            confirm.assert_called_once_with(frame, self.task, None)
            confirm.return_value = False
            self.assertEqual(read_pc(frame, self.task, None, 'mail'), Snapshot())
            confirm.reset_mock()
            confirm.return_value = True
            for blocker in ('obtained', 'close_text', 'menu_anchor', 'menu_label', 'events_anchor'):
                hits.add(blocker)
                self.assertEqual(read_pc(frame, self.task, None, 'signin'), Snapshot())
                hits.remove(blocker)
            confirm.assert_not_called()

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
