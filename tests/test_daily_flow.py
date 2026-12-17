import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import unittest

from src.daily_flow.actions import ActionGateway, LeaseBusy, WindowLeaseManager
from src.daily_flow.contracts import ActionPlan, EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.journal import ActionJournal, PendingOperationError
from src.daily_flow.modules.unavailable import UnavailableModule
from src.daily_flow.orchestrator import START_AT, DailyOrchestrator
from src.daily_flow.report import DailyReport


class Driver:
    def __init__(self, pending=None, fail=False):
        self.pending = pending
        self.fail = fail
        self.calls = []

    def send(self, action, boxes):
        self.calls.append((action, tuple(boxes)))
        if self.fail:
            raise OSError('send failed')
        if action == 'MUTATE':
            self.pending = action


class FakeModule:
    def __init__(self, module_id='fake', title='测试模块', order=10, result=None, error=None,
                 evidence_level=EvidenceLevel.LIVE_VERIFIED):
        self.module_id, self.title, self.order = module_id, title, order
        self.config_key = title
        self.evidence_level = evidence_level
        self.result = result
        self.error = error
        self.calls = 0

    def run(self, task, lease, gateway):
        self.calls += 1
        lease.assert_valid()
        if self.error:
            raise self.error
        return self.result or ModuleResult(self.module_id, ModuleStatus.COMPLETED,
                                           self.title, self.evidence_level, returned_home=True)


class Stop(Exception):
    pass


class DeadlineModule(FakeModule):
    def __init__(self, clock):
        super().__init__('deadline', '超时模块', 10)
        self.clock = clock
        self.deadline_seen = None
        self.driver = Driver()

    def run(self, task, lease, gateway):
        self.calls += 1
        self.deadline_seen = gateway.deadline
        self.clock[0] = 2.0
        gateway.dispatch(
            ActionPlan('deadline', 'late', 'HOME', 'MUTATE', '不应发送', timeout=5.0),
            lease, driver=self.driver,
            observe_fresh=lambda: (_ for _ in ()).throw(AssertionError('超时后不得取帧')),
            target_ok=lambda *_: True)


class DailyFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(__file__).resolve().parent / ('.tmp-' + self._testMethodName)
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.journal = ActionJournal(self.tmp / 'daily.json', self.tmp / 'estate.txt')
        self.manager = WindowLeaseManager()
        self.gateway = ActionGateway(SimpleNamespace(), self.journal)
        self.plan = ActionPlan('m', 'a1', 'HOME', 'MUTATE', '增加余额', mutating=True)
        self.view = SimpleNamespace(page='HOME')

    def orchestrate(self, modules, config=None):
        config = {'自动执行授权': True, **(config or {})}
        return DailyOrchestrator(
            SimpleNamespace(), modules, self.gateway, config=config,
            lease_manager=self.manager, propagate_exceptions=(Stop,)).run()

    def test_daily_authorization_requires_a_real_boolean_true(self):
        for invalid in ('false', 'true', 1, None, False):
            with self.subTest(invalid=invalid):
                estate = FakeModule('estate', '城市地产')
                report = self.orchestrate([estate], {'自动执行授权': invalid})
                self.assertEqual(report.overall_status, 'not_authorized')
                self.assertEqual(report.modules[0].status, ModuleStatus.NOT_AUTHORIZED)
                self.assertEqual(estate.calls, 0)
                self.assertFalse(self.journal.has_pending())

    def test_non_finite_or_invalid_timeout_stops_before_any_module(self):
        for timeout in (float('nan'), float('inf'), '-inf', 'invalid', -1, True):
            with self.subTest(timeout=timeout):
                estate = FakeModule('estate', '城市地产')
                report = self.orchestrate([estate], {'总超时（秒）': timeout})
                self.assertEqual(report.overall_status, 'failed')
                self.assertEqual(estate.calls, 0)
                self.assertIn('总超时', report.notes[0])
                self.assertFalse(self.journal.has_pending())

    def test_resume_runs_enabled_suffix_only(self):
        modules = [FakeModule('estate', '城市地产', 10), FakeModule('signin', '活动签到', 20),
                   FakeModule('mail', '邮件', 30), FakeModule('detective', '侦探行令', 50)]
        report = self.orchestrate(modules, {START_AT: '邮件', '侦探行令': False})
        self.assertEqual([m.calls for m in modules], [0, 0, 1, 0])
        self.assertEqual(report.overall_status, 'completed')
        self.assertEqual([m.module_id for m in report.modules], ['mail'])

    def test_training_authorization_failure_never_reports_daily_completion(self):
        for prior_completed, home_confirmed in ((False, False), (True, False), (False, True)):
            with self.subTest(prior_completed=prior_completed, home_confirmed=home_confirmed):
                estate = FakeModule('estate', '城市地产', 10)
                training = FakeModule('training', '历练', 35, result=ModuleResult(
                    'training', ModuleStatus.NOT_AUTHORIZED, title='历练',
                    returned_home=home_confirmed, note='精力授权未确认'))
                roam = FakeModule('roam', '城中漫游', 40)
                report = self.orchestrate(([estate] if prior_completed else []) + [training, roam])
                self.assertEqual(report.overall_status,
                                 'partial' if prior_completed or home_confirmed else 'not_authorized')
                self.assertEqual(report.modules[-2].status, ModuleStatus.NOT_AUTHORIZED)
                self.assertEqual(report.modules[-1].status,
                                 ModuleStatus.COMPLETED if home_confirmed else ModuleStatus.PENDING)
                self.assertEqual(roam.calls, int(home_confirmed))
                self.assertIs(report.returned_home, home_confirmed)

    def test_resume_invalid_disabled_or_offline_start_never_falls_back(self):
        estate = FakeModule('estate', '城市地产', 10)
        mail = FakeModule('mail', '邮件', 20, evidence_level=EvidenceLevel.OFFLINE_VERIFIED)
        for options in ({START_AT: '不存在'}, {START_AT: '邮件'},
                        {START_AT: '城市地产', '城市地产': False}, {START_AT: []}):
            with self.subTest(options=options):
                report = self.orchestrate([estate, mail], options)
                self.assertEqual(report.overall_status, 'start_unavailable')
        self.assertEqual((estate.calls, mail.calls), (0, 0))

    def test_resume_never_bypasses_uncertain_prior_action(self):
        self.journal.legacy_path.write_text('pending', encoding='utf8')
        mail = FakeModule('mail', '邮件')
        report = self.orchestrate([mail], {START_AT: '邮件'})
        self.assertEqual(report.overall_status, 'uncertain')
        self.assertEqual(mail.calls, 0)

    def test_gateway_requires_valid_lease_and_fresh_target(self):
        driver = Driver()
        lease = self.manager.acquire()
        lease.release()
        with self.assertRaises(RuntimeError):
            self.gateway.dispatch(self.plan, lease, driver=driver, observe_fresh=lambda: (self.view, ('x',)),
                                  target_ok=lambda *_: True)
        self.assertEqual(driver.calls, [])

        lease = self.manager.acquire()
        with self.assertRaises(RuntimeError):
            self.gateway.dispatch(self.plan, lease, driver=driver, observe_fresh=lambda: (self.view, ('x',)),
                                  target_ok=lambda *_: False)
        self.assertEqual(driver.calls, [])
        receipt = self.gateway.dispatch(self.plan, lease, driver=driver,
                                        observe_fresh=lambda: (self.view, ('x',)),
                                        target_ok=lambda *_: True)
        self.assertTrue(receipt.dispatched)
        self.assertEqual(driver.calls, [('MUTATE', ('x',))])
        lease.release()

    def test_gateway_refuses_driver_pending_and_marks_journal_uncertain(self):
        lease = self.manager.acquire()
        driver = Driver(pending='MUTATE')
        with self.assertRaises(RuntimeError):
            self.gateway.dispatch(self.plan, lease, driver=driver, observe_fresh=lambda: (self.view, ('x',)),
                                  target_ok=lambda *_: True)
        self.assertEqual(driver.calls, [])

        driver = Driver(fail=True)
        with self.assertRaises(OSError):
            self.gateway.dispatch(self.plan, lease, driver=driver, observe_fresh=lambda: (self.view, ('x',)),
                                  target_ok=lambda *_: True)
        self.assertEqual(len(driver.calls), 1)
        self.assertTrue(self.journal.has_pending())
        record = json.loads(self.journal.path.read_text(encoding='utf8'))
        self.assertIn('OSError', record['uncertain'])
        lease.release()

    def test_pending_created_during_ocr_and_action_timeout_block_send(self):
        lease = self.manager.acquire()
        driver = Driver()

        def late_pending():
            self.journal.legacy_path.write_text('late', encoding='utf8')
            return self.view, ('x',)

        with self.assertRaises(PendingOperationError):
            self.gateway.dispatch(self.plan, lease, driver=driver, observe_fresh=late_pending,
                                  target_ok=lambda *_: True)
        self.assertEqual(driver.calls, [])
        self.journal.legacy_path.unlink()

        clock = [0.0]
        gateway = ActionGateway(SimpleNamespace(), self.journal)
        gateway.clock = lambda: clock[0]
        plan = ActionPlan('m', 'a2', 'HOME', 'MUTATE', 'x', timeout=1.0, mutating=True)

        def slow_ocr():
            clock[0] = 2.0
            return self.view, ('x',)

        with self.assertRaises(RuntimeError):
            gateway.dispatch(plan, lease, driver=driver, observe_fresh=slow_ocr,
                             target_ok=lambda *_: True)
        self.assertEqual(driver.calls, [])
        lease.release()

    def test_journal_begin_confirm_and_legacy_file_never_auto_cleared(self):
        lease = self.manager.acquire()
        driver = Driver()
        receipt = self.gateway.dispatch(self.plan, lease, driver=driver,
                                        observe_fresh=lambda: (self.view, ('x',)),
                                        target_ok=lambda *_: True)
        self.assertTrue(self.journal.has_pending())
        with self.assertRaises(PendingOperationError):
            self.journal.confirm(receipt.token)
        self.journal.confirm(receipt.token, 'balance matched')
        self.assertFalse(self.journal.has_pending())
        lease.release()

        self.journal.legacy_path.write_text('old pending', encoding='utf8')
        with self.assertRaises(PendingOperationError):
            self.journal.assert_clear()
        with self.assertRaises(PendingOperationError):
            self.journal.begin(self.plan)
        self.assertEqual(self.journal.legacy_path.read_text(encoding='utf8'), 'old pending')

    def test_single_flight_lease_and_unauthorized_never_reaches_module(self):
        lease = self.manager.acquire()
        with self.assertRaises(LeaseBusy):
            self.manager.acquire()
        lease.release()
        lease = self.manager.acquire()
        lease.release()
        with self.assertRaises(RuntimeError):
            lease.assert_valid()

        module = FakeModule()
        report = DailyOrchestrator(SimpleNamespace(), [module], self.gateway,
                                   config={'自动执行授权': False},
                                   lease_manager=self.manager).run()
        self.assertEqual(module.calls, 0)
        self.assertEqual(report.overall_status, 'not_authorized')
        self.assertEqual(report.modules[0].status, ModuleStatus.NOT_AUTHORIZED)

    def test_pending_or_busy_blocks_all_modules(self):
        self.journal.legacy_path.write_text('old pending', encoding='utf8')
        module = FakeModule()
        report = self.orchestrate([module])
        self.assertEqual(module.calls, 0)
        self.assertTrue(report.pending)
        self.assertEqual(report.overall_status, 'uncertain')

        self.journal.legacy_path.unlink()
        lease = self.manager.acquire()
        report = self.orchestrate([module])
        lease.release()
        self.assertEqual(module.calls, 0)
        self.assertEqual(report.overall_status, 'busy')

    def test_unimplemented_is_explicit_and_not_fake_completion(self):
        report = self.orchestrate([UnavailableModule('signin', '活动签到', 20)])
        self.assertEqual(report.overall_status, 'partial')
        self.assertEqual(report.modules[0].status, ModuleStatus.NOT_IMPLEMENTED)
        self.assertEqual(report.action_count, 0)

    def test_failure_isolated_but_uncertain_or_no_return_stops_following(self):
        failed = FakeModule('a', 'A', 10, ModuleResult('a', ModuleStatus.FAILED, 'A',
                                                       returned_home=True, note='普通失败'))
        completed = FakeModule('b', 'B', 20)
        report = self.orchestrate([failed, completed])
        self.assertEqual((failed.calls, completed.calls), (1, 1))
        self.assertEqual([r.status for r in report.modules],
                         [ModuleStatus.FAILED, ModuleStatus.COMPLETED])
        self.assertEqual(report.overall_status, 'failed')

        uncertain = FakeModule('a', 'A', 10, ModuleResult('a', ModuleStatus.UNCERTAIN, 'A',
                                                          actions=1, returned_home=True))
        second = FakeModule('b', 'B', 20)
        report = self.orchestrate([uncertain, second])
        self.assertEqual(second.calls, 0)
        self.assertTrue(report.pending)
        self.assertEqual(report.overall_status, 'uncertain')
        self.assertEqual(report.modules[-1].status, ModuleStatus.PENDING)

        stopped = FakeModule('a', 'A', 10, ModuleResult('a', ModuleStatus.NOT_RETURNED, 'A',
                                                        returned_home=False))
        second = FakeModule('b', 'B', 20)
        report = self.orchestrate([stopped, second])
        self.assertEqual(second.calls, 0)
        self.assertEqual(report.overall_status, 'not_returned')
        self.assertFalse(report.returned_home)

        no_home = FakeModule('a', 'A', 10, ModuleResult('a', ModuleStatus.COMPLETED, 'A',
                                                         returned_home=None))
        second = FakeModule('b', 'B', 20)
        report = self.orchestrate([no_home, second])
        self.assertEqual(second.calls, 0)
        self.assertEqual(report.overall_status, 'not_returned')

    def test_framework_stop_propagates_and_releases_lease(self):
        module = FakeModule(error=Stop('stop'))
        with self.assertRaises(Stop):
            self.orchestrate([module])
        lease = self.manager.acquire()
        lease.release()

    def test_pending_created_between_modules_blocks_next(self):
        class Writer(FakeModule):
            def run(self, task, lease, gateway):
                self.calls += 1
                gateway.journal.legacy_path.write_text('pending', encoding='utf8')
                return ModuleResult('a', ModuleStatus.COMPLETED, 'A', returned_home=True)

        first = Writer('a', 'A', 10)
        second = FakeModule('b', 'B', 20)
        report = self.orchestrate([first, second])
        self.assertEqual((first.calls, second.calls), (1, 0))
        self.assertTrue(report.pending)
        self.assertEqual(report.overall_status, 'uncertain')
        self.assertEqual(report.modules[-1].status, ModuleStatus.UNCERTAIN)

    def test_global_deadline_reaches_module_and_blocks_input(self):
        clock = [0.0]
        module = DeadlineModule(clock)
        report = DailyOrchestrator(
            SimpleNamespace(), [module], self.gateway,
            config={'自动执行授权': True, '总超时（秒）': 1},
            lease_manager=self.manager, clock=lambda: clock[0]).run()
        self.assertEqual(module.calls, 1)
        self.assertEqual(module.deadline_seen, 1.0)
        self.assertEqual(module.driver.calls, [])
        self.assertEqual(report.modules[0].status, ModuleStatus.FAILED)
        self.assertIn('超过总超时', report.modules[0].note)
        self.assertNotEqual(report.overall_status, 'completed')

    def test_report_schema_observation_and_save(self):
        report = DailyReport.create()
        report.modules.append(ModuleResult('estate', ModuleStatus.COMPLETED, '城市地产',
                                           EvidenceLevel.LIVE_PARTIAL, actions=2,
                                           verified_actions=2, returned_home=True, note='已核验'))
        report.action_count, report.verified_count, report.returned_home = 2, 2, True
        report.finish('completed')
        observation = report.to_observation()
        self.assertEqual(observation.page, '一键日常')
        self.assertEqual(observation.items[0].value, 'completed')
        path = report.save(self.tmp / 'reports')
        data = json.loads(path.read_text(encoding='utf8'))
        self.assertEqual(data['modules'][0]['status'], 'completed')
        self.assertEqual(data['returned_home'], True)
        self.assertNotIn('frame', data)


if __name__ == '__main__':
    unittest.main()
