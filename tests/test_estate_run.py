import unittest
from dataclasses import replace
from types import SimpleNamespace

from src.estate import View, HOME, CITY, MENU, ESTATE, EMPTY
from src.estate_run import EstateRun, ESC, BONUS, INCOME, button


class EstateRunTests(unittest.TestCase):
    def setUp(self):
        self.runflow = EstateRun(0)
        self.time = 0
        self.keys = []
        self.start = View(ESTATE, (33, 0), (1, 0), (90, 40), True, None, (10, 30), 1, False, True)
        self.mid = replace(self.start, balance=(100, 70), milestone=(80, None), red=True, milestone_ready=False)
        self.paid = replace(self.mid, balance=(133, 70), amount=(0, 0), available=False, cooldown=298)
        self.show(View(HOME), View(), View(MENU), View(CITY))
        self.assertEqual(self.keys, [ESC, CITY, '地产'])

    def show(self, *pages):
        for page in pages:
            for _ in range(2):
                self.time += .2
                key = self.runflow.tick(page, self.time)
                if key:
                    self.keys.append(key)

    def back(self):
        self.show(View(CITY), View(), View(MENU), View(HOME))
        self.assertTrue(self.runflow.home)
        self.assertEqual(self.keys[-3:], [ESC]*3)

    def test_both_rewards_and_return(self):
        self.show(self.start, self.start, View(), self.mid, self.mid, View(), self.paid)
        self.back()
        self.assertEqual(self.keys[3:-3], [BONUS, INCOME])
        self.assertIn('增量与收益一致', self.runflow.report())

    def test_live_start_inside_menu_and_stop_on_uncertainty(self):
        self.runflow = EstateRun(self.time, stop_uncertain=True)
        self.keys.clear()
        self.show(View(MENU), View(CITY), self.start, View(), self.start)
        self.time += 11
        self.show(self.start, self.mid, self.paid)
        self.assertTrue(self.runflow.finished)
        self.assertEqual(self.keys, [CITY, '地产', BONUS])
        self.assertIn('结果不明', self.runflow.report('所选窗口'))

    def test_skip_and_income_only(self):
        self.show(self.paid)
        self.back()
        self.assertEqual(len(self.keys), 6)
        self.setUp()
        self.show(self.mid, self.paid)
        self.back()
        self.assertEqual(self.keys[3:-3], [INCOME])

    def test_uncertain_never_retries(self):
        for first, wrong, key in [(self.start, replace(self.mid, balance=(100, 40)), BONUS),
                                  (self.mid, replace(self.paid, amount=(0, None)), INCOME)]:
            self.setUp()
            self.show(first, first, wrong, wrong, wrong)
            self.time += 11
            self.show(wrong)
            self.back()
            self.assertEqual(self.keys[3:-3], [key])
            self.assertIn('结果不明', self.runflow.report())

    def test_milestone_during_cooldown(self):
        first = replace(self.start, available=False, cooldown=150, amount=(0, 0))
        after = replace(self.mid, available=False, cooldown=149, amount=(0, 0))
        self.show(first, after)
        self.back()
        self.assertEqual(self.keys[3:-3], [BONUS])
        self.assertIn('直接跳过', self.runflow.report())

    def test_no_blind_input(self):
        self.show(replace(self.start, balance=EMPTY))
        self.back()
        self.assertEqual(len(self.keys), 6)
        box = SimpleNamespace(name=BONUS, x=100, y=360, width=60, height=20)
        self.assertEqual(button(BONUS, [box]), (130, 370))
        self.assertIsNone(button(BONUS, [box, box]))
        box.y = 99
        self.assertIsNone(button(BONUS, [box]))
