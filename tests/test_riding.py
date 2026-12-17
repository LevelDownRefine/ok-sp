import unittest
from unittest.mock import patch

try:
    import numpy as np
    from src.daily_flow.modules.riding import Player, _arrow, _energy
except ModuleNotFoundError as error:
    if error.name not in ('numpy', 'cv2'):
        raise
    np = None


@unittest.skipIf(np is None, '需要 OK 便携包中的视觉库')
class RidingTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.player = Player()

    def step(self, *seen):
        def find(name, x, y, r, b, threshold=.90):
            if name[5:] in seen:
                return ((x+r)//2, (y+b)//2)
        return self.player.step(self.frame, None, find)

    def test_directions_come_from_current_frame(self):
        y, x = np.indices((107, 480))
        right = (abs(y-48) < 26) & (abs(x + abs(y-48) - 250) < 3)
        self.assertEqual(_arrow(right)[1], 1)
        self.assertEqual(_arrow(right[:, ::-1])[1], -1)
        self.assertEqual(_arrow(abs(y-48) < 3)[1], 0)
        for mask, key in ((right, 'd'), (right[:, ::-1], 'a')):
            self.frame[48:476, :, 2] = np.repeat(np.repeat(mask, 4, axis=0), 4, axis=1)*255
            move = self.step('laps', 'time', 'hoof', 'shift')
            self.assertEqual(move['keys'], ('w', key))
            self.assertLessEqual(move['seconds'], .12)

    def test_setup_needs_route_and_available_button(self):
        self.assertEqual(self.step('title', 'first', 'confirm')['page'], 'unknown')
        self.assertEqual(self.step('title', 'stage', 'select', 'confirm', 'first')['page'], 'setup')
        self.assertEqual(self.step('title', 'map', 'second', 'confirm')['page'], 'setup')
        self.assertEqual(self.step('title', 'chosen', 'ready', 'final')['page'], 'unknown')
        self.frame[927:976, 1575:1647] = 220
        self.assertEqual(self.step('title', 'chosen', 'ready', 'final')['page'], 'setup')

    def test_interruption_and_stuck_release_input(self):
        for seen in ((), ('shift', 'time'), ('hoof', 'laps', 'time'), ('finish',)):
            self.assertNotIn('keys', self.step(*seen))
        for _ in range(12):
            last = self.step('laps', 'time', 'hoof', 'shift', 'zero')
        self.assertEqual(last['page'], 'stuck')
        self.assertNotIn('keys', last)

    def energy_bar(self, percent):
        bar = self.frame[1034:1041, 787:1134]
        bar[:] = (44, 42, 40)
        end = round(bar.shape[1]*percent/100)
        bar[:, :end] = (165, 220, 144)
        bar[:, 265:end] = (248, 252, 250)

    def test_boost_until_low_then_wait_for_full_bar(self):
        race = ('laps', 'time', 'hoof', 'shift', 'ms')
        for percent, boost in ((65, False), (100, True), (74, True), (21, True),
                               (8, False), (90, False), (100, True), (0, False)):
            self.energy_bar(percent)
            result = self.step(*race)
            self.assertEqual(result['energy'], percent)
            self.assertEqual('shift' in result['keys'], boost)

    def test_steering_does_not_reset_shift_but_interruption_does(self):
        race = ('laps', 'time', 'hoof', 'shift', 'ms')
        self.energy_bar(100)
        self.assertEqual(self.step(*race)['keys'], ('w', 'shift'))
        self.energy_bar(60)
        with patch('src.daily_flow.modules.riding._course', return_value=((36, -1), (0, 0), (-1, -1))):
            self.assertEqual(self.step(*race)['keys'], ('w', 'a', 'shift'))
        self.assertNotIn('keys', self.step('finish'))
        self.assertEqual(self.step(*race)['keys'], ('w',))
        self.energy_bar(100)
        self.assertIn('shift', self.step(*race)['keys'])
        self.assertNotIn('shift', self.step(*race, 'zero')['keys'])
        self.assertNotIn('shift', self.step(*race[:-1])['keys'])

    def test_obscured_or_plain_white_bar_cannot_boost(self):
        race = ('laps', 'time', 'hoof', 'shift', 'ms')
        self.energy_bar(100)
        self.assertIn('shift', self.step(*race)['keys'])
        self.frame[1034:1041, 905:965] = 30
        self.assertIsNone(_energy(self.frame))
        self.assertNotIn('shift', self.step(*race)['keys'])
        self.frame[1034:1041, 787:1134] = 250
        self.assertIsNone(_energy(self.frame))
        self.assertNotIn('shift', self.step(*race)['keys'])

    def test_result_never_exposes_paid_button_or_guesses_last_stage(self):
        self.assertEqual(self.step('success', 'best', 'cost', 'again')['page'], 'unknown')
        reward = self.step('success', 'best', 'cost', 'skip', 'again')
        self.assertLess(reward['skip'][0], 900)
        self.assertIsNone(reward['again'])
        self.assertNotIn('click', reward)
        final = self.step('success', 'best', 'items', 'exit', 'again')
        self.assertIsNone(final['last'])
        self.assertIsNone(final['next'])
        self.assertTrue(final['won'])
        self.assertLess(final['exit'][0], final['again'][0])
