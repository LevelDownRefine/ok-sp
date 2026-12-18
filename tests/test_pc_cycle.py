from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.journal import ActionJournal
from src.daily_flow.orchestrator import DailyOrchestrator
from src.daily_flow.modules.mail import MailModule
from src.daily_flow.modules.detective import DetectiveModule, TASKS, TRACK
from src.daily_flow.modules.pc_ui import TODO_TRAINING, page, read_pc
from src.daily import Item, TODO as ROAM_TODO, READY as ROAM_READY
from src.daily_flow.modules.reward_ui import (
    CLOSE, ESC, EVENTS, HOME, MAIL, MENU, OVERLAY, PC, ROAM, SIGN, Profile, Snapshot, Target,
)
from src.daily_flow.modules.roam import RoamModule
from src.daily_flow.modules.signin import DONE, READY, WAIT, SignInModule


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
            for remaining in (set(), {'mail_footer'}, {'mail_anchor'}, {'mail_footer', 'hud_h'}):
                hits.clear()
                hits.update(remaining)
                self.assertEqual(read_pc(frame, self.task, None, 'mail'), Snapshot())
            confirm.assert_not_called()

    def run_screens(self, module, *screens):
        state = iter(screens)
        self.current = next(state)
        def send(key, _):
            self.sent.append(key)
            self.current = next(state, self.current)
        driver = SimpleNamespace(send=send)
        with WindowLeaseManager().acquire() as lease:
            return module(Profile(execution_scope=PC)).execute(
                self.task, lease, self.gateway, driver, lambda: self.current)

    def mail(self, *screens):
        return self.run_screens(MailModule, *screens)

    def test_open_menu_direct_entry_and_home_esc(self):
        tasks = page(TASKS, (Target('pass_track_tab', (797, 64)),), ('done', 16, 200, 7200, False, False))
        track = page(TRACK, (Target('pass_tasks_tab', (888, 64)),), ('done', 16, 200, 7200, False, False))
        cases = (
            (SignInModule, 'events_entry', (page(SIGN, payload=(DONE,) * 7),)),
            (MailModule, 'mail_entry', (self.done,)),
            (RoamModule, 'roam_entry', (page(ROAM, payload=(100, (), (), (100, 80, 60, 40, 20))),)),
            (DetectiveModule, 'pass_entry', (tasks, track)),
        )
        for module, entry, path in cases:
            with self.subTest(entry=entry):
                menu = page(MENU, (Target(entry, (500, 480)),))
                for start in ((), (self.home,)):
                    self.sent.clear()
                    result = self.run_screens(module, *start, menu, *path, self.home)
                    self.assertTrue(result.returned_home)
                    self.assertEqual(self.sent[:len(start)+1], ([ESC] if start else []) + [entry])
                    self.assertEqual(self.sent.count(entry), 1)
                self.sent.clear()
                self.run_screens(module, page(MENU))
                self.assertEqual(self.sent, [])

    def test_both_calendar_orders_check_each_once(self):
        menu = page(MENU, (Target('events_entry', (449, 481)),))
        ready = (DONE, READY) + (WAIT,)*5
        taken = (DONE, DONE) + (WAIT,)*5
        first = Target('calendar_entry', (136, 212))
        second = Target('sign_entry', (124, 319))
        opening = page(SIGN, (first, Target('signin_claim', (818, 772))), ready)
        calendar = page(EVENTS, (second, Target('calendar_claim', (1275, 490))), ready)
        done_sign = page(SIGN, (first,), taken)
        done_calendar = page(EVENTS, (second,), taken)
        for screens, steps in (
            ((opening, done_sign, calendar, done_calendar), ['signin_claim', 'calendar_entry', 'calendar_claim']),
            ((calendar, done_calendar, opening, done_sign), ['calendar_claim', 'sign_entry', 'signin_claim']),
            ((done_sign, done_calendar), ['calendar_entry']),
        ):
            self.sent.clear()
            result = self.run_screens(SignInModule, self.home, menu, *screens, self.home)
            self.assertEqual(self.sent, [ESC, 'events_entry', *steps, ESC])
            self.assertEqual(result.verified_actions, len(steps)-1)
            self.assertTrue(result.returned_home)
            self.assertFalse(self.journal.has_pending())

    def test_sign_no_tab_and_unconfirmed_claim(self):
        menu = page(MENU, (Target('events_entry', (449, 481)),))
        no_tab = page(SIGN, (), (DONE,) + (WAIT,)*6)
        result = self.run_screens(SignInModule, self.home, menu, no_tab, self.home)
        self.assertEqual(self.sent, [ESC, 'events_entry', ESC])
        self.assertTrue(result.returned_home)
        self.assertEqual(result.status, ModuleStatus.PARTIAL)
        self.sent.clear()
        opening = page(SIGN, (Target('calendar_entry', (136, 212)), Target('signin_claim', (624, 772))),
                       (READY,) + (WAIT,)*6)
        result = self.run_screens(SignInModule, self.home, menu, opening, self.overlay, opening)
        self.assertEqual(self.sent, [ESC, 'events_entry', 'signin_claim', CLOSE])
        self.assertTrue(self.journal.has_pending())
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)

    def test_mail_disabled_after_one_submission(self):
        result = self.mail(self.home, self.menu, self.ready, self.overlay, self.done, self.menu, self.home)
        self.assertEqual(self.sent, [ESC, 'mail_entry', 'mail_all', CLOSE, ESC, ESC])
        self.assertEqual(result.verified_actions, 1)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def test_pass_collects_experience_before_track_and_stops_after_receipts(self):
        menu = page(MENU, (Target('pass_entry', (1466, 460)),))
        tasks_tab = Target('pass_tasks_tab', (888, 64))
        track_tab = Target('pass_track_tab', (797, 64))
        track = page(TRACK, (tasks_tab,), ('done', 15, 400, 6400, False, True))
        tasks = page(TASKS, (track_tab, Target('pass_tasks_claim', (1404, 989))),
                     ('ready', 15, 400, 6400, False, True))
        gained = page(TASKS, (track_tab,), ('done', 16, 200, 7200, True, False))
        earned = page(TRACK, (tasks_tab, Target('pass_track_claim', (1404, 989))),
                      ('ready', 16, 200, 7200, True, False))
        done = page(TRACK, (tasks_tab,), ('done', 16, 200, 7200, False, False))
        result = self.run_screens(DetectiveModule, self.home, menu, track, tasks, gained, earned,
                                  self.overlay, done, menu, self.home)
        self.assertEqual(self.sent, [ESC, 'pass_entry', 'pass_tasks_tab', 'pass_tasks_claim',
                                     'pass_track_tab', 'pass_track_claim', CLOSE, ESC, ESC])
        self.assertEqual(result.verified_actions, 2)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def test_pass_unconfirmed_experience_never_advances_to_track(self):
        menu = page(MENU, (Target('pass_entry', (1466, 460)),))
        tab = Target('pass_track_tab', (797, 64))
        tasks = page(TASKS, (tab, Target('pass_tasks_claim', (1404, 989))),
                     ('ready', 15, 400, 6400, False, True))
        conflict = page(TASKS, (tab,), ('done', 16, 200, 7100, True, False))
        result = self.run_screens(DetectiveModule, self.home, menu, tasks, conflict)
        self.assertEqual(self.sent, [ESC, 'pass_entry', 'pass_tasks_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())

    def test_mail_overlay_is_not_a_receipt(self):
        result = self.mail(self.home, self.menu, self.ready, self.overlay, self.ready)
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertEqual(self.sent.count('mail_all'), 1)
        self.assertTrue(self.journal.has_pending())

    def test_detective_claims_chronicle_before_record_even_when_opened_on_record(self):
        menu = page(MENU,(Target('pass_entry',(1466,460)),))
        def screen(kind, ready):
            other = TASKS if kind == TRACK else TRACK
            targets = (Target(other+'_tab',(797,64)),)
            if ready:
                targets += (Target(kind+'_claim',(1404,989)),)
            return page(kind,targets,('ready' if ready else 'done',17,200,12000,False,False,
                                      'active_bulk' if ready else 'inactive_bulk'))
        track = screen(TRACK,True)
        result = self.run_screens(DetectiveModule,menu,track,screen(TASKS,True),screen(TASKS,False),
                                  track,screen(TRACK,False),self.home)
        self.assertEqual(self.sent,['pass_entry','pass_tasks_tab','pass_tasks_claim','pass_track_tab',
                                    'pass_track_claim',ESC])
        self.assertEqual(result.verified_actions,2)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def test_roam_requires_exact_points_and_replaced_active_gift(self):
        before = page(ROAM, payload=(20, (('任务一', 60), ('任务二', 20)), (20,), ()))
        after = page(ROAM, payload=(100, (), (100, 80, 60, 40, 20), ()))
        self.assertTrue(RoamModule.verified(before, after))
        self.assertFalse(RoamModule.verified(before, page(ROAM, payload=(99, (), (20,), ()))))
        self.assertFalse(RoamModule.verified(after, page(ROAM, payload=(100, (), (100,), (80, 60, 40, 20)))))
        self.assertTrue(RoamModule.verified(after, page(ROAM, payload=(100, (), (), (100, 80, 60, 40, 20)))))

    def test_roam_replans_after_each_observed_receipt(self):
        menu = page(MENU, (Target('roam_entry', (559, 481)),))
        before = page(ROAM, (Target('roam_claim', (1542, 364)),),
                      (20, (('任务甲', 60), ('任务乙', 20)), (20,), ()))
        tiers = (100, 80, 60, 40, 20)
        ready = page(ROAM, (Target('footprint_claim', (328, 342)),), (100, (), tiers, ()))
        done = page(ROAM, payload=(100, (), (), tiers))
        result = self.run_screens(RoamModule, menu, before, ready, self.overlay, done, self.home)
        self.assertEqual(self.sent, ['roam_entry', 'roam_claim', 'footprint_claim', CLOSE, ESC])
        self.assertEqual(result.verified_actions, 2)
        self.assertIn('初始 20，足迹 100', result.note)
        self.assertIn('礼盒已领 5/5', result.note)
        self.assertFalse(self.journal.has_pending())

    def test_roam_70_claims_energy_task_and_final_two_gifts(self):
        done = (60,40,20)
        claimable = page(ROAM, (Target('roam_claim',(1542,365)),),
                         (70,(('累计消耗150点精力',60),),(),done))
        tier100 = page(ROAM,(Target('footprint_claim',(328,342)),),(130,(),(100,80),done))
        tier80 = page(ROAM,(Target('footprint_claim',(328,429)),),(130,(),(80,),(100,*done)))
        complete = page(ROAM,payload=(130,(),(),(100,80,*done)))
        result = self.run_screens(RoamModule,claimable,tier100,self.overlay,tier80,
                                  self.overlay,complete,self.home)
        self.assertEqual(result.status,ModuleStatus.COMPLETED)
        self.assertEqual(result.verified_actions,3)
        self.assertEqual(self.sent,['roam_claim','footprint_claim',CLOSE,'footprint_claim',CLOSE,ESC])
        self.assertIn('礼盒已领 5/5',result.note)
        self.assertFalse(self.journal.has_pending())

    def test_bad_roam_gift_can_exit_without_claim_and_report_safe_return(self):
        menu = page(MENU,(Target('roam_entry',(559,481)),))
        wrong = page(ROAM,(Target('footprint_claim',(328,688)),),(40,(),(40,20),()))
        result = self.run_screens(RoamModule,menu,wrong,menu,self.home)
        self.assertEqual(result.status,ModuleStatus.FAILED)
        self.assertTrue(result.returned_home)
        self.assertEqual(self.sent,['roam_entry',ESC,ESC])
        self.assertFalse(self.journal.has_pending())

    def test_recovery_does_not_press_again_on_same_page_or_unknown_overlay(self):
        for page_after in (self.done,self.overlay):
            self.sent.clear()
            result = self.mail(self.menu,self.done,page_after)
            self.assertEqual(self.sent,['mail_entry',ESC])
            self.assertFalse(result.returned_home)

    def test_roam_mismatched_gift_target_and_unfinished_deficit(self):
        menu = page(MENU, (Target('roam_entry', (559, 481)),))
        for gifts, point in (((40, 20), (328, 688)), ((20, 40), (328, 601))):
            self.sent.clear()
            state = page(ROAM, (Target('footprint_claim', point),), (40, (), gifts, ()))
            self.run_screens(RoamModule, menu, state)
            self.assertEqual(self.sent, ['roam_entry', ESC])
            self.assertFalse(self.journal.has_pending())
        self.sent.clear()
        result = self.run_screens(RoamModule, menu, page(ROAM, payload=(40, (), (), (40, 20))), self.home)
        self.assertEqual(self.sent, ['roam_entry', ESC])
        self.assertIn('距 100 档还差 60', result.note)

    def test_combined_claim_never_repeats_an_already_removed_row(self):
        menu = page(MENU, (Target('roam_entry', (559, 481)),))
        tier = (100, 80, 60, 40, 20)
        def state(points, rows):
            return page(ROAM, (Target('roam_claim', (1542, 364)),), (points, rows, (), tier, ()))
        a, b, c = ('任务甲', 30), ('任务乙', 30), ('任务丙', 20)
        self.run_screens(RoamModule, menu, state(100, (a,b)), state(160, (c,)), state(180, (b,)))
        self.assertEqual(self.sent, ['roam_entry', 'roam_claim', 'roam_claim', ESC])
        self.assertFalse(self.journal.has_pending())

    def test_menu_handoff_after_combined_roam_claim(self):
        profile = Profile(execution_scope=PC)
        roam = RoamModule(profile)
        detective = DetectiveModule(profile)
        menu = page(MENU, (Target('roam_entry', (559, 481)), Target('pass_entry', (1466, 460))))
        landing = Snapshot(TODO_TRAINING, (Target('roam_tab', (378, 240)),))
        tiers = (100, 80, 60, 40, 20)
        before = page(ROAM, (Target('roam_claim', (1542, 364)),),
                      (100, (('任务甲', 30), ('任务乙', 30)), (), tiers, ()))
        after = page(ROAM, payload=(160, (), (), tiers, ()))
        self.assertFalse(RoamModule.verified(before, page(ROAM, payload=(130, (), (), tiers, ()))))
        tasks_tab = Target('pass_tasks_tab', (888, 64))
        track_tab = Target('pass_track_tab', (797, 64))
        track = page(TRACK, (tasks_tab,), ('done', 16, 200, 7200, False, True))
        tasks = page(TASKS, (track_tab, Target('pass_tasks_claim', (1404, 989))),
                     ('ready', 16, 200, 7200, False, True))
        gained = page(TASKS, (track_tab,), ('done', 17, 200, 8200, True, False))
        earned = page(TRACK, (tasks_tab, Target('pass_track_claim', (1404, 989))),
                      ('ready', 17, 200, 8200, True, False))
        done = page(TRACK, (tasks_tab,), ('done', 17, 200, 8200, False, False))
        def simulate(module, task, lease, gateway, **options):
            def send(key, _):
                self.sent.append(key)
                self.current = next(self.views, self.current)
            return module.execute(task, lease, gateway, SimpleNamespace(send=send),
                                  lambda: self.current, **options)
        for enabled in (True, False):
            self.sent.clear()
            self.current = menu
            follow = (track, tasks, gained, earned, self.overlay, done, menu) if enabled else ()
            self.views = iter((landing, before, after, menu, *follow, self.home))
            config = {'自动执行授权': True, detective.config_key: enabled}
            with patch('src.daily_flow.modules.reward_cycle.RewardModule.run', simulate):
                report = DailyOrchestrator(self.task, [roam, detective], self.gateway, config=config).run()
            self.assertEqual(report.overall_status, 'completed')
            self.assertTrue(report.returned_home)
            self.assertFalse(report.pending)
            self.assertEqual(report.modules[0].returned_menu, enabled)
            self.assertEqual(report.modules[0].returned_home, not enabled)
            self.assertEqual(report.verified_count, 3 if enabled else 1)
            steps = ['pass_entry', 'pass_tasks_tab', 'pass_tasks_claim', 'pass_track_tab',
                     'pass_track_claim', CLOSE, ESC] if enabled else []
            self.assertEqual(self.sent, ['roam_entry', 'roam_tab', 'roam_claim', ESC, *steps, ESC])

    def test_training_landing_switches_once_and_requires_roam(self):
        menu = page(MENU, (Target('roam_entry', (559, 481)),))
        landing = Snapshot(TODO_TRAINING, (Target('roam_tab', (378, 240)),))
        done = page(ROAM, payload=(100, (), (), (100, 80, 60, 40, 20)))
        for path, actions, home in (
            ((landing, done, self.home), ['roam_tab', ESC], True),
            ((done, self.home), [ESC], True),
            ((landing, landing), ['roam_tab'], False),
            ((Snapshot(),), [], False),
        ):
            self.sent.clear()
            result = self.run_screens(RoamModule, self.home, menu, *path)
            self.assertEqual(self.sent, [ESC, 'roam_entry', *actions])
            self.assertEqual(result.returned_home, home)
            self.assertFalse(self.journal.has_pending())

    def test_full_roam_checks_row_replacement_without_touching_completed_gifts(self):
        menu = page(MENU, (Target('roam_entry', (559, 481)),))
        landing = Snapshot(TODO_TRAINING, (Target('roam_tab', (378, 240)),))
        tiers = (100, 80, 60, 40, 20)
        rows = (('任务甲', 30), ('任务乙', 30))
        entries = tuple(Item(n, '1/1 · 足迹 +30', '领取', ROAM_READY) for n, _ in rows)
        other = Item('未完成丙', '0/1 · 足迹 +20', '前往', ROAM_TODO)
        def state(n):
            target = (Target('roam_claim', (1542, 364)),) if n < 2 else ()
            return page(ROAM, target, (100, rows[n:], (), tiers, entries[n:] + (other,)))
        for path in ((state(1), state(2)), (state(2),)):
            self.sent.clear()
            result = self.run_screens(RoamModule, self.home, menu, landing, state(0), *path, self.home)
            self.assertEqual(self.sent, [ESC, 'roam_entry', 'roam_tab', *(['roam_claim'] * len(path)), ESC])
            self.assertTrue(result.returned_home)
            self.assertFalse(self.journal.has_pending())
        stale = page(ROAM, payload=(100, (), (), tiers, (other, Item('任务甲', '0/1', '前往', ROAM_TODO))))
        self.assertFalse(RoamModule.verified(state(0), stale))
        self.assertFalse(RoamModule.verified(state(0), page(ROAM, payload=(100, (), (), tiers, ()))))
        self.sent.clear()
        result = self.run_screens(RoamModule, self.home, menu, landing, state(0), state(0))
        self.assertEqual(self.sent, [ESC, 'roam_entry', 'roam_tab', 'roam_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())
