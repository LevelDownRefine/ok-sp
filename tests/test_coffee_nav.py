"""只验证导航决策，不创建键鼠或游戏窗口。"""
import unittest

from src.daily_flow.modules import coffee_nav as nav

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, '需要 NumPy')
class CoffeeNavTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.hud = {'hud_h': (335, 55), 'coffee_nav_cup': (839, 375),
                    'coffee_nav_counter': (837, 433)}

    def step(self, hits):
        def hit(key, x, y, r, b, threshold=.9):
            if key in hits:
                px, py = hits[key]
                self.assertTrue(x <= px < r and y <= py < b)
                return px, py
        return nav.step(self.frame, None, hit)

    def test_map_requires_destination_location_and_active_button(self):
        mapping = {'coffee_nav_map': (1457, 61), 'coffee_nav_pin': (146, 269),
                   'coffee_nav_location': (1487, 135), 'coffee_nav_travel': (1618, 988)}
        self.assertIsNone(self.step(mapping))
        self.frame[980:996, 1590:1640] = 235
        self.assertEqual(self.step(mapping), ('travel', (1618, 988)))
        for missing in mapping:
            self.assertIsNone(self.step({k: v for k, v in mapping.items() if k != missing}))
        self.assertIsNone(self.step(mapping | self.hud))

    def test_only_follow_visible_centered_machine(self):
        self.assertEqual(self.step(self.hud), ('approach', 'w'))
        self.assertEqual(self.step({'hud_h': (335, 55), 'coffee_nav_cup_near': (822, 358),
                                    'coffee_nav_counter_near': (822, 418)}), ('approach', 'w'))
        self.assertIsNone(self.step({}))
        for missing in self.hud:
            self.assertIsNone(self.step({k: v for k, v in self.hud.items() if k != missing}))
        self.assertIsNone(self.step(self.hud | {'coffee_nav_counter': (887, 433)}))

    def test_partial_prompt_stops_movement_and_full_prompt_hands_off(self):
        prompt = self.hud | {'coffee_enter_key': (945, 565)}
        self.assertIsNone(self.step(prompt))
        prompt['coffee_enter_hint'] = (1080, 566)
        self.assertIsNone(self.step(prompt))
        self.frame[552:568, 1058:1076] = 235
        self.assertEqual(self.step(prompt), ('ready', None))
        self.assertIsNone(self.step(prompt | {'coffee_enter_hint': (1080, 583)}))

    def test_counter_tracks_vertical_camera_shift_but_never_a_different_column(self):
        for suffix, x, y in [('',841,310), ('_near',822,288), ('',839,420)]:
            label = 'coffee_nav_counter'+suffix
            markers = {'hud_h': (335,55), 'coffee_nav_cup'+suffix: (x,y), label: (x-1,y+58)}
            self.assertEqual(self.step(markers), ('approach', 'w'))
            self.assertIsNone(self.step(markers | {label:(x-9,y+58)}))
            self.assertIsNone(self.step(markers | {label:(x-1,y+70)}))
            self.assertIsNone(self.step(markers | {'coffee_enter_key':(945,565)}))
            self.frame[552:568,1058:1076]=235
            self.assertEqual(self.step(markers | {'coffee_enter_key':(945,565),
                                                  'coffee_enter_hint':(1080,566)}), ('ready', None))
