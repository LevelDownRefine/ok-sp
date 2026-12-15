from dataclasses import replace
import unittest

from src.estate import CITY, DONE, EMPTY, ESTATE, HOME, MENU, READY, UNKNOWN, EstateSession, View


class EstateTests(unittest.TestCase):
    def setUp(self):
        self.s = EstateSession()
        self.t = 0
        self.first = View(ESTATE, (42, 0), (3, 0), (100, 50), True, None, (10, 20), 1)
        self.mid = replace(self.first, balance=(110, 70), milestone=EMPTY, red=True)
        self.paid = replace(self.mid, amount=(0, 0), balance=(152, 70), available=False, cooldown=299)

    def feed(self, *views):
        for view in views:
            self.t += .6
            result = self.s.feed(view, self.t)
        return result

    def test_route_and_two_rewards(self):
        for page in (HOME, MENU, CITY):
            self.assertEqual(self.feed(View(page), View(page)).page, page)
        self.feed(self.first, self.first, View(), self.mid)
        mid = self.feed(self.mid)
        self.assertIn('里程碑余额增量', mid.note)
        self.assertEqual(mid.items[0].state, READY)
        self.assertEqual(mid.items[-1].state, UNKNOWN)
        self.assertEqual(self.feed(View(), self.paid).page, UNKNOWN)
        result = self.feed(replace(self.paid, cooldown=298))
        self.assertEqual(result.items[0].state, DONE)
        self.assertIn('04:58', result.items[0].evidence)

    def test_missing_or_conflicting_evidence(self):
        for fields in [dict(balance=(152, 71)), dict(balance=(None, 70)), dict(amount=(0, None)),
                       dict(amount=(1, 0)), dict(rate=(2, 0)), dict(stage=2), dict(cooldown=None)]:
            with self.subTest(fields=fields):
                after = replace(self.paid, **fields)
                result = self.feed(View(MENU), self.mid, self.mid, after, after)
                self.assertNotEqual(result.items[0].state, DONE)
        self.assertNotEqual(self.feed(View(CITY), self.paid, self.paid).items[0].state, DONE)

    def test_expiry_and_animation(self):
        self.feed(self.mid, self.mid, View())
        self.t += 15
        self.assertNotEqual(self.feed(self.paid, self.paid).items[0].state, DONE)
        self.assertEqual(self.feed(replace(self.paid, cooldown=301)).page, UNKNOWN)
        self.assertFalse(replace(self.first, amount=(None, 0)).ready)
        self.assertFalse(replace(self.first, amount=(0, 0), red=True).ready)
