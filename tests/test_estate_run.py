import unittest
from types import SimpleNamespace

from src.estate_run import BONUS, button


class EstateRunTests(unittest.TestCase):
    def test_no_blind_input(self):
        box = SimpleNamespace(name=BONUS, x=100, y=360, width=60, height=20)
        self.assertEqual(button(BONUS, [box]), (130, 370))
        self.assertIsNone(button(BONUS, [box, box]))
        box.y = 99
        self.assertIsNone(button(BONUS, [box]))
