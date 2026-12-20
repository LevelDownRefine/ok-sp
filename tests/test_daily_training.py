"""只模拟一键日常与历练交接，不创建真实游戏输入实例。"""
from types import SimpleNamespace
from unittest import TestCase, skipIf
from unittest.mock import Mock, patch

from src.daily_flow.actions import ActionGateway, acquire_window_lease
from src.daily_flow.contracts import EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.journal import NoPendingJournal
from src.daily_flow.orchestrator import DailyOrchestrator
from tests.test_daily_flow_estate import load_task

try:
    from src.daily_flow.modules import daily_training, training_run as tr
except ModuleNotFoundError as error:
    if error.name != 'numpy':
        raise
    tr = None


@skipIf(tr is None, '需要 NumPy')
class DailyTrainingTests(TestCase):
    def setUp(self):
        self.task, _ = load_task()
        self.window = SimpleNamespace(hwnd=7, visible_monitors=[])
        self.native = SimpleNamespace(hwnd_window=self.window, target=7, size=(1920,1080), check=Mock())
        self.task.executor.interaction = SimpleNamespace(foreground_input=Mock(return_value=self.native))
        self.task.executor.method = SimpleNamespace(hwnd_window=self.window)
        self.task.executor.feature_set = Mock()
        self.task.executor.next_frame = lambda: SimpleNamespace(shape=(1080,1920,3))
        self.task.config['自动执行授权'] = True
        self.gateway = ActionGateway(self.task, NoPendingJournal())

    def test_dropdown_stays_off_in_new_and_legacy_configs(self):
        self.assertEqual(self.task.default_config[tr.TARGET], tr.OFF)
        self.assertEqual(self.task.config_type[tr.TARGET]['options'], [tr.OFF,*tr.training_options.GROUPS])
        self.assertEqual(self.task.config[tr.RATE], tr.SINGLE)
        self.assertEqual(self.task.default_config[tr.RUNS],3)
        self.assertEqual(self.task.default_config[tr.BUDGET],180)
        self.assertIs(self.task.config[tr.ALLOW], False)
        self.assertIs(self.task.config[tr.combat.OPTIONAL['parry']], False)
        for name in (tr.TARGET, tr.ALLOW, tr.RATE):
            self.task.config.pop(name, None)
        self.assertNotIn('training', [m.module_id for m in self.task.build_modules()])
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE})
        for allow, rate in ((False,tr.DOUBLE), (True,0), (True,59), (True,61), ('true',tr.SINGLE)):
            self.task.config.update({tr.ALLOW:allow, tr.RATE:rate})
            modules = [m.module_id for m in self.task.build_modules()]
            self.assertNotIn('training', modules)
            self.assertIn('roam', modules)
        self.task.executor.interaction.foreground_input.assert_not_called()

    def test_offscreen_description_and_estimate_follow_saved_config(self):
        """不开界面：读取任务说明、选项说明和运行前写入的预计消耗，核对数字与实际策略同源。"""
        self.assertIn('单倍 30', self.task.description)
        self.assertNotIn('三场双倍', self.task.description)
        self.assertIn('90', self.task.config_description[tr.BUDGET])
        self.assertIn('180', self.task.config_description[tr.BUDGET])
        self.assertIn('仅当连续挑战上限为 1 场时，预算可填 0。多场需填写总预算', self.task.config_description[tr.BUDGET])
        self.assertNotIn('填 0 只打一场', self.task.config_description[tr.BUDGET])
        shown = lambda: dict(c.args for c in self.task.info_set.call_args_list)[tr.ESTIMATE]
        self.task.build_modules()
        self.assertIn('未启用', shown())
        selected = {tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE}
        for change, expected in (({tr.ALLOW:True}, '单倍 30 精力/场 · 计划 3 场 · 预算 180 · 本轮预计最多 3 场、90 精力'),
                                 ({tr.ALLOW:True, tr.RATE:tr.DOUBLE}, '最多 3 场、180 精力'),
                                 ({tr.ALLOW:True, tr.RATE:tr.DOUBLE, tr.BUDGET:100}, '最多 1 场、60 精力'),
                                 ({tr.ALLOW:True, tr.RUNS:1, tr.BUDGET:0}, '最多 1 场、30 精力')):
            self.task.config = {**self.task.default_config, '自动执行授权': True, **selected, **change}
            self.assertIn('training', [m.module_id for m in self.task.build_modules()])
            self.assertIn(expected, shown())
            self.assertIn('不是实际扣除', shown())
        for change, reason in (({tr.ALLOW:False}, '未授权'), ({tr.ALLOW:True, tr.RUNS:3, tr.BUDGET:0}, '总精力预算'),
                               ({tr.ALLOW:True, tr.RATE:tr.DOUBLE, tr.BUDGET:30}, '低于单场')):
            self.task.config = {**self.task.default_config, **selected, **change}
            self.task.build_modules()
            self.assertIn(reason, shown())
            self.assertNotIn('最多', shown())
        self.task.executor.interaction.foreground_input.assert_not_called()

    def test_one_receipt_then_home_before_roam(self):
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE, tr.ALLOW:True, tr.RATE:tr.DOUBLE})
        modules = self.task.build_modules()
        names = [m.module_id for m in modules]
        self.assertEqual(names[names.index('mail'):names.index('roam')+1], ['mail','training','roam'])
        trainer = modules[names.index('training')]
        seen = []
        def train(task, native, lease, journal, *, prepare, target, receipt, direct_only):
            self.assertIs(task, self.task)
            self.assertIs(native, self.native)
            self.assertIs(journal, self.gateway.journal)
            self.assertTrue(direct_only)
            self.assertTrue(task._daily_simple_confirmed)
            self.assertIs(prepare, daily_training.training_nav.prepare)
            lease.assert_valid()
            receipt.submitted = receipt.verified = receipt.exited = True
            seen.append((target,lease))
            return '已核对双倍结算'
        def roam(task, lease, gateway):
            seen.append(('roam',lease))
            return ModuleResult('roam', ModuleStatus.COMPLETED, returned_home=True)
        follower = SimpleNamespace(module_id='roam',title='漫游',order=40,
                                   evidence_level=EvidenceLevel.PC_TEST,run=roam)
        mode = self.task.prepare_daily.__globals__['battle_mode']
        with patch.object(mode,'available',return_value=True), \
                patch.object(mode,'ensure_simple') as ensure, \
                patch.object(tr,'run_training',side_effect=train), \
                patch.object(daily_training,'read_pc',return_value=SimpleNamespace(page=daily_training.HOME)) as home:
            report = DailyOrchestrator(self.task,[follower,trainer],self.gateway).run()
        ensure.assert_called_once()
        self.assertEqual([n for n,_ in seen],[tr.EXERCISE,'roam'])
        self.assertIs(seen[0][1],seen[1][1])
        self.assertEqual(home.call_count,2)
        self.assertEqual(report.verified_count,1)
        with acquire_window_lease() as lease:
            self.assertEqual(trainer.run(self.task,lease,self.gateway).status, ModuleStatus.FAILED)

    def test_no_follow_up_after_unknown_or_unconfirmed_home(self):
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE,tr.ALLOW:True,tr.RATE:tr.DOUBLE})
        self.task._daily_simple_confirmed = True
        def simulate(task,native,lease,journal,*,receipt,**kwargs):
            receipt.submitted = True
            receipt.verified = receipt.exited = confirmed
            return '模拟结果'
        for confirmed in (False,True):
            with acquire_window_lease() as lease, patch.object(tr,'run_training',side_effect=simulate), \
                    patch.object(daily_training,'read_pc',return_value=SimpleNamespace(page='unknown')):
                result = daily_training.DailyTraining(tr.EXERCISE).run(self.task,lease,self.gateway)
                self.assertFalse(result.returned_home)
                self.assertEqual(result.status, ModuleStatus.NOT_RETURNED if confirmed else ModuleStatus.UNCERTAIN)

    def test_unreadable_training_level_skips_to_roam_after_safe_return(self):
        from src.daily_flow.modules import training_return
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE, tr.ALLOW:True, tr.RATE:tr.DOUBLE})
        trainer = daily_training.DailyTraining(tr.EXERCISE)
        follower = SimpleNamespace(module_id='roam',title='漫游',order=40, supports_menu=True,
                                   evidence_level=EvidenceLevel.PC_TEST, run=Mock(return_value=ModuleResult(
                                       'roam', ModuleStatus.COMPLETED, returned_home=True)))
        mode = self.task.prepare_daily.__globals__['battle_mode']
        with patch.object(mode,'available',return_value=True), patch.object(mode,'ensure_simple'), \
                patch.object(tr,'run_training',side_effect=tr.TrainingSkip('未确认最高难度')), \
                patch.object(training_return,'back',return_value='menu') as back:
            report = DailyOrchestrator(self.task,[trainer,follower],self.gateway).run()
        self.assertTrue(back.call_args.kwargs['keep_menu'])
        self.assertEqual(report.modules[0].status,ModuleStatus.SKIPPED_NO_WORK)
        self.assertTrue(report.modules[0].returned_menu)
        self.assertEqual(report.verified_count,0)
        follower.run.assert_called_once()

    def test_only_single_direct_button_accepts_selected_map(self):
        import numpy as np
        frame = np.full((1080,1920,3), 228, np.uint8)
        names = {'training_travel', 'training_travel_cost', 'training_direct_left',
                 'training_direct_right', 'training_flame_map'}
        hit = lambda name,*a,**kw: (1624,986) if name in names else None
        for target in tr.TARGETS:
            scene = tr.recognize(frame, self.task, hit, target=target)
            self.assertEqual(scene.page, 'travel' if target == '燃烧实验' else 'unknown')
        names.remove('training_direct_left')
        self.assertIsNone(tr.training_targets.direct(frame, hit))
        names.update({'training_direct_left','training_track','training_nearby'})
        with self.assertRaisesRegex(RuntimeError, '没有副本直达按钮'):
            tr.recognize(frame, self.task, hit, target='燃烧实验')

    def test_wrong_target_never_falls_back_to_exercise_or_nearby_pin(self):
        def hit(name,*args,**kwargs):
            return (30,30) if name in {'training_notice','training_indirect'} else None
        with self.assertRaisesRegex(RuntimeError,'没有副本直达按钮'):
            tr.recognize(None,self.task,hit)
        with patch.object(tr.training_targets,'recognize',return_value=tr.Scene()) as lookup:
            other = tr.TARGETS[1]
            tr.recognize(None,self.task,lambda *args:None,target=other)
            self.assertEqual(lookup.call_args.args[-1],other)
            tr.recognize(None,self.task,lambda *args:None,target='未开放')
            lookup.assert_called_once()

    def test_target_change_or_expired_lease_stops_before_navigation(self):
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.TARGETS[1],tr.ALLOW:True,tr.RATE:tr.DOUBLE})
        self.task._daily_simple_confirmed = True
        with acquire_window_lease() as lease:
            old = daily_training.DailyTraining(tr.EXERCISE)
            self.assertIs(old.run(self.task,lease,self.gateway).status,ModuleStatus.NOT_AUTHORIZED)
            self.gateway.deadline = 0
            selected = daily_training.DailyTraining(tr.TARGETS[1])
            self.assertIs(selected.run(self.task,lease,self.gateway).status,ModuleStatus.FAILED)
        self.task.executor.interaction.foreground_input.assert_not_called()

    def test_daily_requires_direct_travel_even_after_opening_preparation(self):
        self.task.config.update({tr.TARGET:'日常筹备','日常筹备':tr.EXERCISE,tr.ALLOW:True,tr.RATE:tr.DOUBLE})
        scene = [tr.Scene('prep',(344,420),240)]
        moves=[]
        def send(name,point,guard):
            guard()
            moves.append(name)
            scene[0] = (tr.Scene('list',(872,458),240) if name=='training_prep'
                        else tr.Scene('open_prompt'))
        native = SimpleNamespace(click_client=send)
        clock = [0]
        self.task.sleep = lambda _: clock.__setitem__(0,clock[0]+1)
        with patch.object(tr,'monotonic',side_effect=lambda:clock[0]), self.assertRaisesRegex(RuntimeError,'直接快速移动'):
            tr.execute(self.task,native,Mock(),NoPendingJournal(),lambda reward:scene[0],lambda:None,direct_only=True)
        self.assertEqual(moves,['training_prep','training_list'])
