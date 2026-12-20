"""独立历练多目标队列：设置解析、共用预算、跨副本衔接与停止条件。

真实的 run_rounds、execute 和 training_nav.prepare 走替身画面；只替换取帧会话、战斗和返回。
不连接游戏、不发真实输入。真实跨副本导航（退出结算后的落点、换副本后列表与直达按钮）未实机验证。
"""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.journal import ActionJournal
from tests import test_training_cost_display as display

tr = display.tr
if tr is not None:
    from src.daily_flow.modules import training_nav, training_queue as tq
    from src.daily_flow.modules.training_vision import Scene

HAS_OK = importlib.util.find_spec('ok') is not None
A, B, C = '实战锻炼', '资金筹集', '燃烧实验'


def item(target, rounds):
    group = next(g for g, names in tr.training_options.GROUPS.items() if target in names)
    return tq.label(group, target, rounds)


@unittest.skipIf(tr is None, '需要 NumPy')
class QueueSettingsTests(unittest.TestCase):
    def config(self, queue, **change):
        return {tr.ALLOW: True, tr.RATE: tr.SINGLE, tr.RUNS: 1, tr.BUDGET: 120, tq.QUEUE: queue, **change}

    def test_options_cover_normal_targets_with_round_choices(self):
        self.assertEqual(len(tq.OPTIONS), len(tr.TARGETS)*tq.MAX_ROUNDS)
        self.assertNotIn('永恒与瞬息', {target for _, target, _ in tq.OPTIONS.values()})
        self.assertEqual(tq.read({tq.QUEUE: [item(A, 2), item(B, 3)]}),
                         (tq.QueueItem('日常筹备', A, 2), tq.QueueItem('日常筹备', B, 3)))
        self.assertEqual(tq.read({}), ())       # 旧配置没有此键
        self.assertEqual(tq.read({tq.QUEUE: []}), ())

    def test_ambiguous_or_unknown_settings_are_refused(self):
        for value, reason in (('实战锻炼 2', '应为列表'), ([item(A, 1)]*9, '最多 8 项'),
                              (['实战锻炼 · 2 场'], '第 1 项无法识别'), ([item(A, 1), 3], '第 2 项无法识别'),
                              (['重案回顾 · 永恒与瞬息 · 1 场'], '无法识别'), ([item(A, 9)], '无法识别'),
                              ([item(A, 1), None], '第 2 项')):
            with self.subTest(value=value):
                with self.assertRaisesRegex(tq.QueueError, reason):
                    tq.read({tq.QUEUE: value})
                self.assertIn(reason, tq.estimate({tq.QUEUE: value}).text())

    def test_estimate_shares_one_budget_in_order(self):
        two = [item(A, 2), item(B, 2)]
        plan = tq.estimate(self.config(two))
        self.assertEqual((plan.counts, plan.base.max_runs, plan.base.max_energy), ((2, 2), 4, 120))
        self.assertIn('队列 2 项', plan.text())
        self.assertIn('不是实际扣除', plan.text())
        self.assertEqual(plan.plan_text(), '1. 日常筹备·实战锻炼 计划 2 场，预计最多 2 场；'
                                           '2. 日常筹备·资金筹集 计划 2 场，预计最多 2 场')
        self.assertEqual(tq.estimate(self.config(two, **{tr.BUDGET: 90})).counts, (2, 1))
        self.assertEqual(tq.estimate(self.config(two, **{tr.BUDGET: 60})).counts, (2, 0))
        self.assertEqual(tq.estimate(self.config(two, **{tr.RATE: tr.DOUBLE})).counts, (2, 0))
        self.assertIn('预留 45', tq.estimate(self.config(two, **{tr.RESERVE: 45})).text())
        # 场数设置不影响队列；预算、授权和预留沿用原规则。
        self.assertEqual(tq.estimate(self.config(two, **{tr.RUNS: 99})).counts, (2, 2))
        for change, reason in (({tr.BUDGET: 20}, '低于单场费用'), ({tr.BUDGET: 0}, '须填写本轮总精力预算'),
                               ({tr.ALLOW: False}, '允许消耗精力领奖'), ({tr.RATE: '旧倍率'}, '允许消耗精力领奖'),
                               ({tr.RESERVE: 999}, '预留精力设置无效'), ({tr.BUDGET: 999}, '设置无效')):
            with self.subTest(change=change):
                plan = tq.estimate(self.config(two, **change))
                self.assertIn(reason, plan.text())
                self.assertNotIn('最多', plan.text())
        # 总共一场时预算可填 0，按单场费用计。
        self.assertEqual(tq.estimate(self.config([item(C, 1)], **{tr.BUDGET: 0})).counts, (1,))


class FakeGame:
    """按 tests/test_training_run.py 的画面替身扩展到多个副本；会话按项创建。"""

    def __init__(self, case, energy=240, unavailable=(), unclear=None, stop_at_item=None, edit_at_item=None,
                 walk_only=(), indirect_after_combat=False):
        self.case = case
        self.energy = energy
        self.unavailable = set(unavailable)
        self.walk_only = set(walk_only)  # 列表点「前往」后直接走向入口，没有直达确认
        self.indirect_after_combat = indirect_after_combat
        self.unclear = unclear      # (目标, 第几次领取)：提交后结算页一直不出现
        self.stop_at_item = stop_at_item  # 第 n 个会话的首次守卫抛出失焦
        self.edit_at_item = edit_at_item  # 第 n 个会话开始时修改队列设置
        self.state = Scene('world')
        self.target = None
        self.sessions = []
        self.moves = []
        self.back_calls = []
        self.claims = {}
        self.now = [0.]

    # 会话与取帧 -----------------------------------------------------------
    def open_session(self, task, native, lease, *, target, settings, navigable=False):
        self.case.assertTrue(navigable)
        self.target = target
        self.sessions.append(target)
        number = len(self.sessions)
        if number == self.edit_at_item:
            task.config[tq.QUEUE] = list(task.config[tq.QUEUE])[:1]

        def guard():
            if number == self.stop_at_item:
                raise RuntimeError('游戏窗口失去前台')
            settings()

        def sample(reward=False, *, leaving=False):
            guard()
            page = self.state.page
            if page == 'indirect':
                raise tr.TrainingSkip('没有副本直达按钮，未前往或追踪')  # 与 recognize 相同
            if leaving and page in ('open_prompt', 'gate_walk'):
                return Scene('world')  # 上一副本入口按大世界导航识别
            if page == 'list':
                return Scene('list', (872, 458), self.energy)
            return self.state

        return SimpleNamespace(sample=sample, guard=guard, turn_probe=None)

    # 输入替身（参数与真实驱动相同：键名、按住秒数、守卫） ------------------
    def click(self, name, point, guard):
        guard()
        self.moves.append((self.target, name))
        if name == 'training_list':
            self.state = (Scene('indirect') if self.target in self.unavailable else
                          Scene('gate_walk') if self.target in self.walk_only else Scene('travel', (1624, 986)))
        elif name == 'training_travel':
            self.state = Scene('gate_walk')
        elif name == 'training_enter':
            self.state = Scene('battle')
        elif name == 'training_confirm':
            self.case.assertTrue(self.case.journal.has_pending())
            self.claims[self.target] = self.claims.get(self.target, 0)+1
            self.energy -= 30
            if self.unclear == (self.target, self.claims[self.target]):
                self.state = Scene('unknown')
            else:
                self.state = Scene('result', (708, 988))
        elif name == 'training_result':
            self.state = Scene('open_prompt')
        else:
            self.case.fail(name)

    def keys(self, keys, seconds, guard):
        guard()
        self.case.assertEqual(seconds, .06 if keys == ('f',) else .12)
        self.moves.append((self.target, keys[0]))
        self.state = {'gate_walk': Scene('open_prompt'),
                      'open_prompt': Scene('enter', (1675, 987), self.energy, 4),
                      'reward_walk': Scene('reward_prompt'),
                      'reward_prompt': Scene('single', (1132, 762), self.energy, alternate=(1314, 611)),
                      }[self.state.page]

    def esc(self, guard):
        guard()
        self.moves.append((self.target, 'esc'))
        self.case.assertIn(self.state.page, ('world', 'open_prompt', 'gate_walk'))
        self.state = Scene('menu', (300, 300))

    def point(self, action, point, guard):
        guard()
        self.moves.append((self.target, action))
        self.case.assertEqual((action, self.state.page), ('roam_entry', 'menu'))
        self.state = Scene('list')

    def combat(self, *args, training):
        self.moves.append((self.target, 'combat'))
        self.state = Scene('indirect') if self.indirect_after_combat else Scene('reward_walk')
        return '模拟战斗结束'

    def back(self, task, native, lease, gateway, target, *, keep_menu=False, home_only=False, settings=None):
        self.case.assertTrue(keep_menu)
        self.case.assertFalse(home_only)
        self.case.assertIsNotNone(settings)
        settings()
        self.back_calls.append((target, self.state.page))
        if self.state.page == 'stuck':
            return None
        self.moves.append((target, 'back'))
        self.state = Scene('menu', (300, 300))
        return 'menu'

    def clock(self):
        return self.now[0]

    def sleep(self, seconds):
        self.now[0] += seconds


@unittest.skipIf(tr is None, '需要 NumPy')
class QueueRunTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.journal = ActionJournal(Path(folder.name)/'pending.json', Path(folder.name)/'legacy.txt')

    def run_queue(self, queue, game=None, budget=120, reserve=0, **kwargs):
        self.game = game = game or FakeGame(self, **kwargs)
        self.task = SimpleNamespace(config={tr.ALLOW: True, tr.RATE: tr.SINGLE, tr.RUNS: 1, tr.BUDGET: budget,
                                            tr.RESERVE: reserve, tq.QUEUE: list(queue)},
                                    info_set=Mock(), sleep=game.sleep)
        native = SimpleNamespace(click_client=game.click, activity_keys=game.keys,
                                 send_reward_esc=game.esc, send_reward_point=game.point)
        items = tq.read(self.task.config)
        self.report = tq.QueueReport.of(items)
        with patch.object(tq.training_run, 'open_session', game.open_session), \
                patch.object(tq.training_return, 'back', game.back), \
                patch.object(tr.combat, 'run_combat', game.combat), \
                patch.object(tr, 'monotonic', game.clock), patch.object(training_nav, 'monotonic', game.clock), \
                patch('src.daily_flow.battle_mode.available', return_value=False), \
                acquire_window_lease() as lease:
            return tq.run_queue(self.task, native, lease, self.journal, items, self.report,
                                prepare=training_nav.prepare)

    def count(self, name, target=None):
        return sum(1 for t, move in self.game.moves if move == name and target in (None, t))

    def test_card_example_two_plus_two_with_one_shared_budget(self):
        result = self.run_queue([item(A, 2), item(B, 2)], budget=120)
        self.assertEqual(self.game.claims, {A: 2, B: 2})
        self.assertEqual(self.report.verified, 4)
        self.assertIsNone(self.report.stop)
        self.assertEqual(result, '1. 日常筹备·实战锻炼：已核验 2/2 场\n2. 日常筹备·资金筹集：已核验 2/2 场')
        # 每项只走一次列表和直达；同一副本第 2 场在入口原地再进，不重新传送。
        for target in (A, B):
            self.assertEqual(self.count('training_list', target), 1)
            self.assertEqual(self.count('training_travel', target), 1)
            self.assertEqual(self.count('training_enter', target), 2)
        self.assertEqual(self.count('esc'), 2)  # 每项从大世界开主菜单一次
        self.assertFalse(self.journal.has_pending())
        self.assertEqual(self.game.energy, 240-120)

    def test_budget_is_not_reset_when_switching_and_stops_below_one_round(self):
        result = self.run_queue([item(A, 2), item(B, 2)], budget=90)
        self.assertEqual(self.game.claims, {A: 2, B: 1})
        self.assertIn('2. 日常筹备·资金筹集：已核验 1/2 场，停止：预算或剩余精力不足', result)
        # 预算刚好用完：第 2 项在任何输入前停止，不导航、不再开场。
        result = self.run_queue([item(A, 2), item(B, 2), item(C, 1)], budget=60)
        self.assertEqual(self.game.claims, {A: 2})
        self.assertEqual(self.game.sessions, [A])
        self.assertNotIn(B, {target for target, _ in self.game.moves})
        self.assertIn('不足一场', self.report.stop)
        self.assertTrue(result.endswith('2. 日常筹备·资金筹集：未开始\n3. 潜质探索·燃烧实验：未开始'))

    def test_mixed_available_targets_skip_only_after_confirmed_safe_return(self):
        result = self.run_queue([item(A, 1), item(B, 1), item(C, 1)], unavailable={B})
        self.assertEqual(self.game.claims, {A: 1, C: 1})
        self.assertEqual(self.game.back_calls, [(B, 'indirect')])
        # 只有前往或追踪时不点任何替代按钮，也不传送。
        self.assertEqual([m for t, m in self.game.moves if t == B], ['esc', 'roam_entry', 'training_list', 'back'])
        self.assertIn('2. 日常筹备·资金筹集：未入场，已跳过（没有副本直达按钮，未前往或追踪；已确认回到主菜单）', result)
        self.assertIn('3. 潜质探索·燃烧实验：已核验 1/1 场', result)
        self.assertEqual(self.report.verified, 2)
        # 跳过不消耗预算：同一预算下第 3 项照常进行。
        self.assertIsNone(self.report.stop)

    def test_switch_requires_direct_travel_not_walking_route(self):
        # 列表点击后未出现直达按钮（例如直接走向入口）：不接受，返回安全页面后跳过该项。
        self.run_queue([item(A, 1), item(C, 1), item(B, 1)], walk_only={C})
        self.assertEqual(self.game.claims, {A: 1, B: 1})
        self.assertEqual([m for t, m in self.game.moves if t == C], ['esc', 'roam_entry', 'training_list', 'back'])
        self.assertEqual(self.report.items[1].status, 'skipped')
        self.assertIn('未确认所选历练支持直接快速移动', self.report.items[1].note)

    def test_item_stopped_after_entry_never_returns_or_continues(self):
        # 已入场后出现无法处理的画面：不自动返回，不开始下一项。
        self.run_queue([item(A, 1), item(B, 1)], indirect_after_combat=True)
        self.assertEqual(self.game.claims, {})
        self.assertEqual(self.game.back_calls, [])
        self.assertEqual(self.game.sessions, [A])
        self.assertIn('已入场后停止', self.report.stop)
        self.assertFalse(self.journal.has_pending())

    def test_partial_item_stops_queue_instead_of_switching(self):
        # 同一项第 2 场入口读数与扣减不符：本项未打满，整个队列停止，不跳去下一项。
        game = FakeGame(self)
        original = game.click

        def click(name, point, guard):
            original(name, point, guard)
            if name == 'training_result':
                game.energy += 30  # 精力恢复也按不符处理
        game.click = click
        result = self.run_queue([item(A, 2), item(B, 1)], game=game)
        self.assertEqual(game.claims, {A: 1})
        self.assertEqual(game.sessions, [A])
        self.assertIn('第 1 项未打满', self.report.stop)
        self.assertIn('扣减不符', result)
        self.assertTrue(result.endswith('2. 日常筹备·资金筹集：未开始'))

    def test_unconfirmed_return_after_skip_stops_queue(self):
        game = FakeGame(self, unavailable={B})
        original = game.click

        def click(name, point, guard):
            original(name, point, guard)
            if game.state.page == 'indirect':
                game.state = Scene('stuck')
        game.click = click
        game.open_session_original = game.open_session

        def open_session(*args, **kwargs):
            session = game.open_session_original(*args, **kwargs)
            sample = session.sample

            def stuck(reward=False, *, leaving=False):
                if game.state.page == 'stuck':
                    raise tr.TrainingSkip('没有副本直达按钮，未前往或追踪')
                return sample(reward, leaving=leaving)
            session.sample = stuck
            return session
        game.open_session = open_session
        result = self.run_queue([item(A, 1), item(B, 1), item(C, 1)], game=game)
        self.assertEqual(game.claims, {A: 1})
        self.assertEqual(game.sessions, [A, B])
        self.assertIn('未确认回到大世界或主菜单', self.report.stop)
        self.assertTrue(result.endswith('3. 潜质探索·燃烧实验：未开始'))

    def test_interruption_before_second_item_stops_whole_queue(self):
        with self.assertRaisesRegex(RuntimeError, '失去前台'):
            self.run_queue([item(A, 1), item(B, 1)], stop_at_item=2)
        self.assertEqual(self.game.claims, {A: 1})
        self.assertNotIn(B, {target for target, _ in self.game.moves})  # 第 2 项没有任何输入
        self.assertEqual(self.game.back_calls, [])
        self.assertEqual(self.report.items[0].status, 'done')
        self.assertIn('失去前台', self.report.stop)
        self.assertFalse(self.journal.has_pending())

    def test_unclear_previous_receipt_keeps_record_and_never_reclaims(self):
        with self.assertRaisesRegex(RuntimeError, '未确认历练下一步'):
            self.run_queue([item(A, 2), item(B, 1)], unclear=(A, 1))
        self.assertEqual(self.game.claims, {A: 1})       # 只提交一次
        self.assertEqual(self.game.sessions, [A])        # 不开始下一项
        self.assertTrue(self.journal.has_pending())       # 待核记录保留
        self.assertEqual(self.report.items[0].receipt.submitted, True)
        self.assertEqual(self.report.items[0].receipt.verified, False)
        self.assertEqual(self.report.paid(), 1)
        self.assertIn('未开始', self.report.text())
        # 再次调用：有待核记录时队列在任何输入前停止（独立入口启动时另有 journal.assert_clear）。
        game = FakeGame(self)
        self.run_queue([item(B, 1)], game=game)
        self.assertEqual((game.moves, game.sessions), ([], []))
        self.assertIn('待核验', self.report.stop)

    def test_adjacent_same_target_continues_at_entrance_with_checked_balance(self):
        result = self.run_queue([item(A, 1), item(A, 1), item(B, 1)])
        self.assertEqual(self.game.claims, {A: 2, B: 1})
        self.assertEqual(self.count('training_list', A), 1)
        self.assertEqual(self.count('training_travel', A), 1)
        self.assertEqual(self.count('training_enter', A), 2)
        self.assertNotIn('停止', result)
        # 入口读数与上一项扣减不符：同一副本接续时停止整个队列，不跳到下一项。
        game = FakeGame(self)
        original = game.click

        def click(name, point, guard):
            original(name, point, guard)
            if name == 'training_result':
                game.energy -= 5  # 期间另有花费
        game.click = click
        self.run_queue([item(A, 1), item(A, 1), item(B, 1)], game=game)
        self.assertEqual(game.claims, {A: 1})
        self.assertIn('扣减不符', self.report.stop)
        self.assertEqual(game.back_calls, [])
        self.assertEqual(game.sessions, [A, A])

    def test_reserve_applies_across_items(self):
        # 余额 120、预留 60：只够两场；第 2 项入场前按核实余额停止。
        self.run_queue([item(A, 2), item(B, 2)], game=FakeGame(self, energy=120), budget=240, reserve=60)
        self.assertEqual(self.game.claims, {A: 2})
        self.assertIn('低于预留 60', self.report.stop)

    def test_editing_queue_mid_run_stops(self):
        with self.assertRaisesRegex(RuntimeError, '历练队列、倍率、授权、预算或预留精力变化'):
            self.run_queue([item(A, 1), item(B, 1)], edit_at_item=2)
        self.assertEqual(self.game.claims, {A: 1})
        self.assertNotIn(B, {target for target, _ in self.game.moves})


@unittest.skipIf(tr is None, '需要 NumPy')
class QueueSessionTests(unittest.TestCase):
    """open_session 的 leaving 只把上一副本入口改按大世界识别。"""

    def test_leaving_reinterprets_previous_entrance_only_when_navigable(self):
        window = SimpleNamespace(hwnd=7)
        native = SimpleNamespace(size=(1920, 1080), hwnd_window=window, target=7, check=Mock())
        features = SimpleNamespace(check_size=lambda frame: True, feature_exists=lambda name: True)
        frame = SimpleNamespace(shape=(1080, 1920, 3))
        task = SimpleNamespace(config={'总超时（秒）': 60}, executor=SimpleNamespace(
            feature_set=features, method=SimpleNamespace(hwnd_window=window)),
            next_frame=lambda: frame, check_exit_policy=Mock(), info_set=Mock())
        settings = Mock()
        with patch.object(tr.FrameGate, 'accept', lambda self, f, *a, **k: f), \
                patch.object(tr, 'check_key_runtime'), \
                patch.object(tr, 'recognize', return_value=Scene('open_prompt')), \
                patch.object(training_nav, 'navigation_scene', return_value=Scene('world')), \
                acquire_window_lease() as lease:
            session = tr.open_session(task, native, lease, target=B, settings=settings, navigable=True)
            self.assertEqual(session.sample().page, 'open_prompt')
            self.assertEqual(session.sample(leaving=True).page, 'world')
            plain = tr.open_session(task, native, lease, target=B, settings=settings)
            self.assertEqual(plain.sample(leaving=True).page, 'open_prompt')
        self.assertTrue(settings.call_count >= 6)  # 每次取帧前后都核对设置


@unittest.skipIf(tr is None, '需要 NumPy')
class QueueReturnSettingsTests(unittest.TestCase):
    """training_return.back 接受队列的设置核对，不再按一键日常下拉框比较目标。"""

    def test_back_uses_queue_settings_instead_of_dropdown(self):
        from tests.test_training_return import ReturnTests
        from src.daily_flow.modules import training_return
        harness = ReturnTests('test_pin_cancel_once_and_skip_to_menu')
        harness.setUp()
        harness.task.config[tr.TARGET] = '潜质探索'  # 下拉框与队列项不同
        settings = Mock()
        states = [('menu', None)]*3
        lease = self.enterContext(acquire_window_lease())
        with patch.object(training_return, 'recognize', side_effect=states), \
                patch('src.daily_flow.modules.training_return.check_key_runtime'):
            page = training_return.back(harness.task, harness.native, lease, harness.gateway, B,
                                        keep_menu=True, settings=settings)
        self.assertEqual(page, 'menu')
        self.assertTrue(settings.called)
        settings.side_effect = RuntimeError('历练队列、倍率、授权、预算或预留精力变化，本轮停止')
        with patch.object(training_return, 'recognize', side_effect=states), \
                patch('src.daily_flow.modules.training_return.check_key_runtime'), \
                self.assertRaisesRegex(RuntimeError, '队列'):
            training_return.back(harness.task, harness.native, lease, harness.gateway, B,
                                 keep_menu=True, settings=settings)
        self.assertEqual(harness.inputs, [])
        # 不传 settings 时保持原行为：下拉框与目标不符即停止。
        with patch.object(training_return, 'recognize', side_effect=states), \
                patch('src.daily_flow.modules.training_return.check_key_runtime'), \
                self.assertRaisesRegex(RuntimeError, '历练目标或授权已变化'):
            training_return.back(harness.task, harness.native, lease, harness.gateway, B, keep_menu=True)


@unittest.skipIf(tr is None, '需要 NumPy')
class StandaloneQueueTaskTests(display.StandaloneTrainingDisplayTests):
    # 复用父类的 TrainingTask 构造与替身，不重复运行父类测试。
    test_new_config_is_single_and_description_matches = None
    test_estimate_is_shown_before_training_and_reasons_block_promise = None

    def info(self):
        return dict(c.args for c in self.task.info_set.call_args_list)

    def test_without_queue_the_old_single_target_path_is_used(self):
        self.assertEqual(self.task.default_config[tq.QUEUE], [])
        expected = tr.estimate({**self.task.default_config, tr.ALLOW: True}).text()
        for saved in ({}, {tq.QUEUE: []}):
            config = {**self.task.default_config, tr.ALLOW: True, **saved}
            if not saved:
                config.pop(tq.QUEUE)
            self.task.config = config
            self.task.info_set.reset_mock()
            with self.subTest(saved=saved), patch.object(tr, 'run_training', return_value='单目标') as single, \
                    patch.object(tq, 'run_queue') as queue:
                self.task.run()
                queue.assert_not_called()
                single.assert_called_once()
                self.assertEqual(single.call_args.kwargs['target'], tr.EXERCISE)
                self.assertIs(single.call_args.kwargs['prepare'], self.module.prepare)
                self.assertNotIn('direct_only', single.call_args.kwargs)
                self.assertEqual(self.info()[tr.ESTIMATE], expected)
                self.assertNotIn(tq.PLAN, self.info())
                self.assertEqual(self.info()['结果'], '单目标')

    def test_invalid_queue_refuses_before_any_training(self):
        self.task.config = {**self.task.default_config, tr.ALLOW: True, tq.QUEUE: ['实战锻炼 2']}
        with patch.object(tr, 'run_training') as single, patch.object(tq, 'run_queue') as queue:
            self.task.run()
        single.assert_not_called()
        queue.assert_not_called()
        self.assertEqual(self.info()[tr.VERIFIED], '未开始')
        self.assertIn('第 1 项无法识别', self.info()[tr.STOP])
        self.assertIn('不消耗精力', self.info()[tr.ESTIMATE])
        # 未授权：队列不做战斗接手，直接拒绝。
        self.task.config = {**self.task.default_config, tq.QUEUE: [item(A, 1)]}
        with patch.object(tq, 'run_queue') as queue:
            self.task.run()
        queue.assert_not_called()
        self.assertIn('允许消耗精力领奖', self.info()[tr.STOP])

    def test_plan_is_shown_before_start_and_report_after(self):
        seen = {}

        def run(task, native, lease, journal, items, report, *, prepare):
            seen.update(self.info())
            self.assertIs(prepare, self.module.prepare)
            report.items[0].status = 'done'
            report.items[0].receipt = tr.TrainingReceipt(entered=True, submitted=True, verified=True, exited=True)
            report.items[1].status = 'stopped'
            report.items[1].note = '预算或剩余精力不足以领取下一场，已停止'
            report.stop = '第 2 项未打满：预算或剩余精力不足以领取下一场，已停止'
            return report.text()

        self.task.config = {**self.task.default_config, tr.ALLOW: True, tr.BUDGET: 120,
                            tq.QUEUE: [item(A, 1), item(B, 2)]}
        with patch.object(tq, 'run_queue', side_effect=run), patch.object(tr, 'run_training') as single:
            self.task.run()
        single.assert_not_called()
        self.assertIn('队列 2 项', seen[tr.ESTIMATE])
        self.assertIn('本轮预计最多 3 场、90 精力', seen[tr.ESTIMATE])
        self.assertIn('2. 日常筹备·资金筹集 计划 2 场', seen[tq.PLAN])
        info = self.info()
        self.assertEqual(info[tr.VERIFIED], '1/3')
        self.assertIn('第 2 项未打满', info[tr.STOP])
        self.assertIn('1. 日常筹备·实战锻炼：已核验 1/1 场', info[tq.RESULT])
        self.assertIn('停止：预算', info['结果'])

    def test_error_shows_per_item_progress_then_propagates(self):
        def fail(task, native, lease, journal, items, report, *, prepare):
            report.items[0].status = 'stopped'
            report.items[0].receipt.submitted = True
            report.stop = '第 1 项：领取结果未明'
            raise RuntimeError('领取结果未明')

        self.task.config = {**self.task.default_config, tr.ALLOW: True, tr.BUDGET: 120,
                            tq.QUEUE: [item(A, 1), item(B, 1)]}
        with patch.object(tq, 'run_queue', side_effect=fail), self.assertRaisesRegex(RuntimeError, '未明'):
            self.task.run()
        info = self.info()
        self.assertEqual(info[tr.VERIFIED], '0/2')
        self.assertEqual(info[tr.STOP], '第 1 项：领取结果未明')
        self.assertIn('2. 日常筹备·资金筹集：未开始', info[tq.RESULT])
        self.assertNotIn('结果', info)


@unittest.skipIf(tr is None or not HAS_OK, '需要 NumPy 与 OK 运行库')
class QueueSavedConfigTests(unittest.TestCase):
    """OK 真实 Config：旧 json 补入空队列，保存的队列原样保留。"""

    def load(self, default, saved, folder):
        from ok.util.config import Config
        if saved is not None:
            Path(folder, 'TrainingTask.json').write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
        return Config('TrainingTask', default, folder=folder)

    def test_old_json_gets_empty_queue_and_saved_queue_survives(self):
        default = display._training_task()[1].default_config
        folder = self.enterContext(TemporaryDirectory())
        old = self.load(default, {tr.ALLOW: True, tr.RATE: tr.DOUBLE}, folder)
        self.assertEqual(old[tq.QUEUE], [])
        self.assertEqual(tq.read(dict(old)), ())
        self.assertIsNone(tq.estimate(dict(old)))
        self.assertEqual(tr.estimate(dict(old)).text(), tr.estimate({**dict(old), tq.QUEUE: None}).text())
        queue = [item(B, 2), item(A, 1)]
        old[tq.QUEUE] = queue
        again = self.load(default, None, folder)
        self.assertEqual(again[tq.QUEUE], queue)
        # 旧 json 的预算是 0：多场队列须先填写总预算，不按默认值猜测。
        self.assertIn('须填写本轮总精力预算', tq.estimate(dict(again)).text())
        # 类型不符（例如手改成字符串）时 OK 回到默认空队列，即原单目标行为。
        broken = self.load(default, {tq.QUEUE: '实战锻炼 2'}, folder)
        self.assertEqual(broken[tq.QUEUE], [])


@unittest.skipIf(tr is None or not HAS_OK or importlib.util.find_spec('PySide6') is None,
                 '需要 OK 运行库与 PySide6')
class QueueEditorOffscreenTests(unittest.TestCase):
    """离屏构造 OK 原生设置编辑器：队列显示为可增删、排序的列表，修改后写入配置文件。"""

    def test_native_list_editor_adds_reorders_and_saves(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from ok.util.config import Config
        try:
            from ok.ui.qt.tasks.config_editors import ListEditor, config_editor
        except Exception as error:  # OK 界面库在此环境不完整
            self.skipTest(f'OK 界面不可用：{type(error).__name__}')
        task = display._training_task()[1]
        folder = self.enterContext(TemporaryDirectory())
        config = Config('TrainingTask', task.default_config, folder=folder)
        editor = config_editor(task.config_type, task.config_description, config, tq.QUEUE,
                               config[tq.QUEUE], task)
        self.assertIsInstance(editor, ListEditor)
        self.assertEqual(editor.options_available, list(tq.OPTIONS))
        self.assertTrue(editor.allow_duplication)
        editor._list_modified([item(A, 2), item(B, 3), item(A, 2)])   # 添加（可重复）
        editor._list_modified([item(B, 3), item(A, 2)])               # 删除与上移
        app.processEvents()
        saved = json.loads(Path(folder, 'TrainingTask.json').read_text(encoding='utf-8'))
        self.assertEqual(saved[tq.QUEUE], [item(B, 3), item(A, 2)])
        self.assertEqual([i.target for i in tq.read(saved)], [B, A])
        editor._list_modified(['手写的副本 · 2 场'])  # 不在选项中的条目被编辑器丢弃
        self.assertEqual(config[tq.QUEUE], [])


if __name__ == '__main__':
    unittest.main()
