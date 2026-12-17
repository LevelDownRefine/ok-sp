"""仅用替身验证历练动作顺序、费用开关与待核保护。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.journal import ActionJournal

try:
    from src.daily_flow.modules import training_run as tr
except ModuleNotFoundError as exc:
    if exc.name != 'numpy':
        raise
    tr = None


@unittest.skipIf(tr is None, '需要 NumPy')
class TrainingRunTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root/'pending.json',root/'legacy.txt')
        self.task = SimpleNamespace(config={tr.ALLOW: True, tr.RATE: tr.DOUBLE}, info_set=Mock(), sleep=Mock())
        self.moves = []
        self.clicks = []
        self.first = tr.Scene('enter', (1675,987),240,4)

    def play(self, start, outcome=None, *, initial='single', energy=240, policy=None, exit_page='open_prompt'):
        state = [start]
        def one():
            return tr.Scene('single',(1132,762),180 if outcome == 'changed' else energy,alternate=(1314,611))
        def two():
            return tr.Scene('double',(1132,762),energy,alternate=(1314,477))
        badge = (self.task.config.get(tr.RATE) == tr.DOUBLE and outcome != 'no_badge') or outcome == 'conflict'

        def send(name, point, guard):
            nonlocal energy
            guard()
            self.moves.append(name)
            self.clicks.append((name, point))
            if name == 'training_confirm':
                self.assertTrue(self.journal.has_pending())
                if outcome == 'interrupt':
                    raise RuntimeError('interrupted')
            if name == 'training_result' and policy:
                energy -= (0 if outcome == 'wrong_deduction' else policy.cost)
            state[0] = {'training_list': tr.Scene('travel',(1624,986)),
                        'training_difficulty': self.first,
                        'training_travel': tr.Scene('gate_walk'),
                        'training_enter': tr.Scene('battle'),
                        'training_single': two(),
                        'training_double': one(),
                        'training_confirm': tr.Scene('result',(708,988),double_badge=badge),
                        'training_result': tr.Scene(exit_page)}[name]

        def keys(buttons, seconds, guard):
            guard()
            self.moves.append(buttons[0])
            state[0] = {'gate_walk': tr.Scene('open_prompt'),
                        'open_prompt': tr.replace(self.first, energy=energy),
                        'reward_walk': tr.Scene('reward_prompt'),
                        'reward_prompt': one() if initial == 'single' else two()
                        }[state[0].page]

        def combat(*args, training, runtime_guard):
            self.assertTrue(training)
            runtime_guard()
            self.moves.append('combat')
            if outcome == 'combat_error':
                raise RuntimeError('战斗异常页')
            if outcome == 'switch_rate':
                self.task.config[tr.RATE] = tr.DOUBLE
            state[0] = tr.Scene('reward_right' if outcome == 'turn' else 'reward_walk')
            return '模拟战斗结束'

        def turn(direction, guard):
            guard()
            self.moves.append(direction)
            state[0] = tr.Scene('reward_right_small' if direction == 'right' else 'reward_walk')

        seen = {}
        def sample(reward):
            page = state[0].page
            seen[page] = seen.get(page, 0)+1
            if outcome == 'approach' and seen[page] == 3:
                if page == 'gate_walk':
                    state[0] = tr.Scene('open_prompt')
                if page == 'reward_walk':
                    state[0] = tr.Scene('reward_prompt')
                    return tr.Scene()  # 模拟 F 尚未完全出现
            if state[0].page == 'battle':
                self.assertFalse(reward)
            if state[0].page.startswith('reward_'):
                self.assertTrue(reward)
            return state[0]

        driver = SimpleNamespace(click_client=send, activity_keys=keys, training_turn=turn)
        with patch.object(tr.combat,'run_combat',side_effect=combat):
            if policy is not None:
                return tr.run_rounds(policy, self.task, driver, Mock(), self.journal, sample,
                                     lambda: None, target=tr.EXERCISE)
            return tr.execute(self.task,driver,Mock(),self.journal,sample,lambda: None)

    def test_one_round_only_and_no_second_payment(self):
        result = self.play(tr.Scene('list',(872,458),240))
        self.assertIn('已显示双倍奖励', result)
        self.assertEqual(self.moves, ['training_list','training_travel','w','f','training_enter',
                                     'combat','w','f','training_single','training_confirm','training_result'])
        self.assertFalse(self.journal.has_pending())

    def test_select_highest_and_recheck_before_entry(self):
        self.play(tr.Scene('difficulty',(210,388),240,4))
        self.assertEqual(self.moves[:2],['training_difficulty','training_enter'])
        self.moves.clear()
        self.play(tr.Scene('difficulty',(210,550),240,6))
        self.assertEqual(self.moves,['training_difficulty'])

    def test_walk_rechecks_prompt_before_moving(self):
        self.play(tr.Scene('list',(872,458),240), 'approach')
        self.assertNotIn('w', self.moves)
        self.assertEqual(self.moves.count('f'), 2)
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertEqual(self.moves.count('combat'), 1)

    def test_visual_turn_then_move_then_f(self):
        self.play(self.first, 'turn')
        self.assertEqual(self.moves[:6], ['training_enter','combat','right','right_small','w','f'])
        self.assertEqual(self.moves.count('training_confirm'), 1)

    def test_jitter_is_navigation_only(self):
        def scene(page,x=500,energy=180):
            return tr.Scene(page,(x,300),energy)
        self.assertTrue(tr._same_view(scene('travel'),scene('travel',504)))
        self.assertFalse(tr._same_view(scene('travel'),scene('travel',505)))
        self.assertFalse(tr._same_view(scene('list'),scene('list',501,120)))
        self.assertFalse(tr._same_view(scene('list'),scene('travel',501)))
        for page in ('difficulty','enter','single','double','result'):
            self.assertFalse(tr._same_view(scene(page),scene(page,501)))

    def test_marker_and_clock_gate_movement(self):
        import numpy as np
        frame = np.zeros((1080,1920,3),np.uint8)
        frame[420:426,1671:1677] = 252
        hints = {'hud_h': (335,54), 'hud_alt': (1838,104), 'training_reward_side': (1644,430)}
        def hit(name, *a, **kw):
            return hints.get(name)
        def read():
            return tr.recognize(frame,self.task,hit,True).page
        self.assertEqual(read(), 'unknown')
        hints['training_reward_arrow'] = (1675,423)
        self.assertEqual(read(), 'reward_right')
        hints['combat_clock'] = (915,177)
        hints['training_reward_f'] = (944,566)
        hints['training_take'] = (1103,566)
        self.assertNotEqual(read(), 'reward_prompt')
        del hints['combat_clock']
        self.assertEqual(read(), 'reward_prompt')

    def test_preview_of_locked_level_selects_previous_unlocked_row(self):
        import numpy as np
        from src.daily_flow.modules import training_level
        image = np.zeros((1080,1920,3), np.uint8)
        anchors = {'training_return_enemy','training_return_preview'}
        def hit(name,*a,**kw):
            return (1,1) if name in anchors else None
        for width, index, number in [(120,4,'四'),(265,5,'五')]:
            image[970:978,1480:1480+width,2] = 218
            with patch.object(training_level,'read_levels',return_value=(index,3)), \
                    patch.object(tr,'_read',side_effect=[[SimpleNamespace(text=value)] for value in
                                 ('实战锻炼','实战锻炼·'+number+'阶')]), \
                    patch.object(tr,'_balance',return_value=135):
                self.assertEqual(tr.recognize(image,self.task,hit),tr.Scene('difficulty',(210,307),135,3))
        anchors.clear()
        self.assertIsNone(tr.recognize(image,self.task,hit).point)

    def test_clipped_decay_scrolls_once_and_requires_a_new_visible_target(self):
        scroll = tr.Scene('scroll',(1160,672),240)
        clock=[0.]
        self.task.sleep=lambda dt:clock.__setitem__(0,clock[0]+dt)
        native = Mock()
        with patch.object(tr,'monotonic',side_effect=lambda:clock[0]), self.assertRaises(tr.TrainingSkip):
            tr.execute(self.task,native,Mock(),self.journal,lambda _:scroll, lambda:None,
                       target='腐化实验', direct_only=True)
        native.training_scroll.assert_called_once()
        native.click_client.assert_not_called()

    def test_default_single_and_no_legacy_authorization(self):
        for daily in (False, True):
            task = SimpleNamespace(default_config={}, config_type={}, config_description={})
            tr.configure(task, daily=daily)
            self.assertIs(task.default_config[tr.ALLOW], False)
            self.assertEqual(task.default_config[tr.RATE], tr.SINGLE)
            self.assertEqual(task.config_type[tr.RATE]['options'], [tr.SINGLE, tr.DOUBLE])
            self.assertNotIn('本轮精力上限', task.default_config)
            task.config = {'允许双倍领奖（消耗60精力）': True, '本轮精力上限': 60}
            self.assertFalse(tr.authorized(task))

    def test_exact_single_cost_and_both_initial_selections(self):
        self.task.config[tr.RATE] = tr.SINGLE
        entry = tr.Scene('enter', (1675,987),30,4)
        self.assertIn('未核实实际倍率', self.play(entry, energy=30))
        self.assertEqual(self.clicks[1:], [('training_confirm',(1132,762)), ('training_result',(708,988))])
        self.clicks.clear()
        self.play(entry, initial='double', energy=30)
        self.assertEqual(self.clicks[1:], [('training_double',(1314,477)),
                                          ('training_confirm',(1132,762)), ('training_result',(708,988))])
        self.assertFalse(self.journal.has_pending())

    def test_no_input_when_energy_is_short_and_no_payment_on_changed_rate(self):
        for rate, amount in ((tr.SINGLE, 29), (tr.DOUBLE, 59)):
            self.task.config[tr.RATE] = rate
            self.play(tr.Scene('list',(872,458),amount))
            self.play(tr.Scene('enter',(1675,987),amount,4))
            self.assertEqual(self.moves, [])
        self.task.config[tr.RATE] = tr.SINGLE
        self.play(self.first, 'switch_rate')
        self.assertNotIn('training_confirm', self.moves)

    def test_single_refuses_conflicting_double_receipt(self):
        self.task.config[tr.RATE] = tr.SINGLE
        with self.assertRaisesRegex(RuntimeError, '双倍标记'):
            self.play(self.first, 'conflict')
        self.assertTrue(self.journal.has_pending())
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertNotIn('training_result', self.moves)

    def test_payout_requires_both_prices_and_corresponding_lit_radio(self):
        import numpy as np
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[746:780, 1028:1070] = 220
        frame[472:483, 1309:1320] = 200
        marks = {'payout', 'confirm', 'confirm_text', 'x1', 'x2'}

        def hit(name, x, y, r, b, threshold):
            key = name.removeprefix('training_')
            if key in marks or (key == 'selected' and y < 500) or (key == 'clear' and y > 500):
                return (x+r)//2, (y+b)//2

        def inspect(price):
            text = ([SimpleNamespace(text=price)], [SimpleNamespace(text='x60获取2倍奖励')])
            with patch.object(tr, '_read', side_effect=text), patch.object(tr, '_balance', return_value=30):
                return tr.recognize(frame, self.task, hit, in_run=True)

        self.assertEqual(inspect('x30获取奖励').page, 'single')
        self.assertEqual(inspect('x60获取奖励').page, 'unknown')
        frame[606:617, 1309:1320] = 200
        self.assertEqual(inspect('x30获取奖励').page, 'unknown')
        frame[472:617, 1309:1320] = 0
        self.assertEqual(inspect('x30获取奖励').page, 'unknown')

    def test_double_requires_positive_badge(self):
        clock = [0.]
        self.task.sleep = lambda dt: clock.__setitem__(0, clock[0]+dt)
        with patch.object(tr, 'monotonic', side_effect=lambda: clock[0]), self.assertRaises(RuntimeError):
            self.play(self.first, 'no_badge', initial='double')
        self.assertTrue(self.journal.has_pending())
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertNotIn('training_double', self.moves)

    def test_budget_and_entry_balance_required(self):
        for allow, rate in ((False,tr.SINGLE),(True,0),(True,'60'),('true',tr.DOUBLE)):
            self.task.config.update({tr.ALLOW: allow, tr.RATE: rate})
            self.play(self.first)
            self.assertEqual(self.moves, [])
        self.task.config.update({tr.ALLOW: True, tr.RATE: tr.DOUBLE})
        self.play(tr.Scene('battle'))
        self.assertEqual(self.moves,['combat'])
        self.play(self.first, 'changed')
        self.assertNotIn('training_confirm',self.moves)

    def test_uncertain_submission_prevents_new_round(self):
        with self.assertRaisesRegex(RuntimeError,'interrupted'):
            self.play(self.first,'interrupt')
        self.assertTrue(self.journal.has_pending())
        with self.assertRaises(RuntimeError):
            self.play(self.first)
        self.assertEqual(self.moves.count('training_confirm'),1)


    def test_opt_in_repeat_confirms_new_balance_and_stops_at_budget(self):
        result = self.play(self.first, policy=tr.RunPolicy(60, 4, 120))
        self.assertIn('第 2 场', result)
        self.assertIn('预算或剩余精力不足', result)
        for move in ('training_enter', 'training_confirm', 'training_result'):
            self.assertEqual(self.moves.count(move), 2)
        self.assertFalse(self.journal.has_pending())

    def test_repeat_accepts_recognized_gate_after_exit_and_rechecks_energy(self):
        for outcome, rounds in ((None, 2), ('wrong_deduction', 1)):
            with self.subTest(outcome=outcome):
                self.moves.clear()
                self.clicks.clear()
                result = self.play(self.first, outcome, policy=tr.RunPolicy(60, 2, 120),
                                   exit_page='gate_walk')
                self.assertEqual(self.moves.count('training_enter'), rounds)
                self.assertEqual(self.moves.count('training_confirm'), rounds)
                end = self.moves.index('training_result')
                self.assertEqual(self.moves[end+1:end+3], ['w', 'f'])
                self.assertFalse(self.journal.has_pending())
                if rounds == 1:
                    self.assertIn('精力读数和上场扣减不符', result)

    def test_repeat_will_not_walk_from_unidentified_world_after_exit(self):
        result = self.play(self.first, policy=tr.RunPolicy(60, 2, 120), exit_page='world')
        self.assertIn('未回到本副本入口', result)
        self.assertEqual(self.moves.count('training_enter'), 1)
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertEqual(self.moves[-1], 'training_result')

    def test_repeat_refuses_unproven_deduction(self):
        result = self.play(self.first, 'wrong_deduction', policy=tr.RunPolicy(60, 2, 120))
        self.assertIn('精力读数和上场扣减不符（应剩 180）', result)
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertEqual(self.moves.count('training_enter'), 1)

    def test_repeat_stops_on_unknown_claim_or_explicit_combat_error(self):
        policy = tr.RunPolicy(60, 2, 120)
        with self.assertRaisesRegex(RuntimeError, '战斗异常页'):
            self.play(self.first, 'combat_error', policy=policy)
        self.assertEqual(self.moves, ['training_enter','combat'])
        self.moves.clear()
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            self.play(self.first, 'interrupt', policy=policy)
        self.assertEqual(self.moves.count('training_confirm'), 1)
        self.assertEqual(self.moves.count('training_enter'), 1)
        self.assertTrue(self.journal.has_pending())

    def test_repeat_requires_explicit_budget_and_daily_stays_one_round(self):
        self.task.config[tr.RUNS] = 2
        with self.assertRaisesRegex(tr.TrainingSkip, '总精力预算'):
            tr.RunPolicy.read(self.task)
        self.task.config[tr.BUDGET] = 120
        self.assertEqual(tr.RunPolicy.read(self.task), tr.RunPolicy(60, 2, 120))
        self.assertEqual(tr.RunPolicy.read(self.task, daily=True), tr.RunPolicy(60, 1, 60))
