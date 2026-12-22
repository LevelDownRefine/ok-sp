import unittest
from dataclasses import replace
from types import SimpleNamespace

from src.estate import View, ESTATE, EMPTY
from src.estate_run import receipt, _accrual_ok, BONUS, INCOME, button


class EstateRunTests(unittest.TestCase):
    def setUp(self):
        self.before = View(ESTATE, (33, 0), (1, 0), (90, 40), True, None, (10, 30), 1, False, False)
        self.paid = replace(self.before, balance=(123, 40), amount=(0, 0), available=False, cooldown=298)

    def test_income_receipt(self):
        self.assertIn('增量与收益一致', receipt(INCOME, self.before, self.paid, self.paid, 2))
        for wrong in (replace(self.paid, cooldown=None), replace(self.paid, amount=(0, None)),
                      replace(self.paid, stage=2), replace(self.paid, available=True)):
            self.assertIsNone(receipt(INCOME, self.before, wrong, self.paid, 2, status_only=True))
        missing = replace(self.paid, balance=EMPTY)
        self.assertIsNone(receipt(INCOME, self.before, missing, self.paid, 2))
        self.assertIn('未逐笔', receipt(INCOME, self.before, missing, self.paid, 2, status_only=True))

    def test_milestone_requires_reward_and_balance_change(self):
        before = replace(self.before, milestone_ready=True)
        after = replace(self.before, balance=(100, 70), milestone=(80, 0))
        self.assertTrue(receipt(BONUS, before, after, after, None))
        for wrong in (replace(after, milestone=before.milestone), replace(after, milestone_ready=None),
                      replace(after, amount=(0, 0)), replace(after, balance=EMPTY)):
            self.assertIsNone(receipt(BONUS, before, wrong, after, None))

    def test_accrual_needs_elapsed_time_and_decreasing_cooldown(self):
        old = replace(self.before, rate=(224, 12))
        after = replace(self.paid, balance=(131, 41), rate=old.rate)
        previous = replace(after, cooldown=299)
        self.assertTrue(receipt(INCOME, old, after, previous, 5, allow_accrual=True))
        self.assertIsNone(receipt(INCOME, old, after, previous, 1, allow_accrual=True))
        self.assertIsNone(receipt(INCOME, old, after, after, 5, allow_accrual=True))
        for extra, rate, elapsed in [((1, 1), (1, 1), 1), ((0, 1), (1, 0), 1),
                                     ((-1, 1), (1, 1), 2), ((1, 0), (1, 1), 11)]:
            self.assertFalse(_accrual_ok(extra, rate, elapsed))

    def test_no_blind_input(self):
        box = SimpleNamespace(name=BONUS, x=100, y=360, width=60, height=20)
        self.assertEqual(button(BONUS, [box]), (130, 370))
        self.assertIsNone(button(BONUS, [box, box]))
        box.y = 99
        self.assertIsNone(button(BONUS, [box]))
