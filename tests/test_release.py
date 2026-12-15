import unittest

from src.daily import DONE, ESTATE, READY, ROAM, TODO, TRAIN, UNKNOWN, Word
from tests.test_daily import check


class ReleaseTests(unittest.TestCase):
    def test_income_panel(self):
        page = [(ESTATE, .08, .07), ('里程碑', .1, .28)]
        for fields, expected in [
            (['当前可领取207,822', '+183/分钟'], READY),
            (['当前可领取', '00', '+183/分钟'], UNKNOWN),
            (['当前可领取', '2,82', '+183/分钟'], UNKNOWN),
            (['当前可领取', '10', '22', '+183/分钟'], UNKNOWN),
            (['01:04:12后可领取收益', '102'], TODO),
        ]:
            words = [(s, .06+.055*i, .16) for i, s in enumerate(fields)]
            with self.subTest(fields=fields):
                self.assertEqual(check(*page, *words).items[0].state, expected)
        external = [('当前可领取', .88, .18), ('200', .2, .16)]
        self.assertEqual(check(*page, *external, marks=[Word('sp_income_ready', .1, .17)]).items[0].state, UNKNOWN)
