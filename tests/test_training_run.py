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
        self.task = SimpleNamespace(config={tr.ALLOW: True, tr.BUDGET: 60}, info_set=Mock(), sleep=Mock())
        self.moves = []
        self.first = tr.Scene('enter', (1675,987),240,4)
        self.ready = tr.Scene('double',(1132,762),240)

    def play(self, start, outcome=None):
        state = [start]

        def send(name, point, guard):
            guard()
            self.moves.append(name)
            if name == 'training_confirm':
                self.assertTrue(self.journal.has_pending())
                if outcome == 'interrupt':
                    raise RuntimeError('interrupted')
            state[0] = {'training_list': tr.Scene('travel',(1624,986)),
                        'training_difficulty': self.first,
                        'training_travel': tr.Scene('gate_walk'),
                        'training_enter': tr.Scene('battle'),
                        'training_single': self.ready,
                        'training_confirm': tr.Scene('result',(708,988)),
                        'training_result': tr.Scene('open_prompt')}[name]

        def keys(buttons, seconds, guard):
            guard()
            self.moves.append(buttons[0])
            state[0] = {'gate_walk': tr.Scene('open_prompt'),
                        'open_prompt': self.first,
                        'reward_walk': tr.Scene('reward_prompt'),
                        'reward_prompt': tr.Scene('single',(1314,611),180 if outcome == 'changed' else 240)
                        }[state[0].page]

        def combat(*args):
            self.moves.append('combat')
            state[0] = tr.Scene('reward_walk')
            return '模拟战斗结束'

        def sample(reward):
            if state[0].page == 'battle':
                self.assertFalse(reward)
            if state[0].page.startswith('reward_'):
                self.assertTrue(reward)
            return state[0]

        driver = SimpleNamespace(click_client=send, activity_keys=keys)
        with patch.object(tr.combat,'run_combat',side_effect=combat):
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

    def test_budget_and_entry_balance_required(self):
        for allow, budget in ((False,60),(True,0),(True,59),('true',60)):
            self.task.config.update({tr.ALLOW: allow, tr.BUDGET: budget})
            self.play(self.first)
            self.assertEqual(self.moves, [])
        self.task.config.update({tr.ALLOW: True, tr.BUDGET: 60})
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
