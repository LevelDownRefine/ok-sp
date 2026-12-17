from types import SimpleNamespace
import unittest

try:
    import numpy as np
    from src.daily_flow.modules.riding import Player
except ModuleNotFoundError as error:
    if error.name not in ('numpy', 'cv2'):
        raise
    np = None


@unittest.skipIf(np is None, '需要便携包中的视觉库')
class RidingLapTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.task = SimpleNamespace(config={'仅测试首圈': True})
        self.player = Player()

    def step(self, *markers, active=True, total=True):
        active_hud = {'laps', 'time', 'hoof', 'shift'} if active else set()
        present = active_hud.union(markers)
        if total:
            present.add('lap_total')

        def find(name, *args, **kwargs):
            return (1, 1) if name[5:] in present else None
        return self.player.step(self.frame, self.task, find)

    def first(self):
        self.assertNotIn('keys', self.step('lap00'))
        self.assertIn('keys', self.step('lap00'))

    def test_first_lap_requires_a_real_lap_change(self):
        self.first()
        # 百分比在圈数前跳到 50%，此时还不能停在过线之前。
        self.assertIn('keys', self.step('lap00', 'half'))
        self.assertNotIn('keys', self.step('lap01', 'half'))
        result = self.step('lap01', 'half')
        self.assertEqual(result['page'], 'lap_done')
        self.assertNotIn('keys', result)
        self.assertEqual(self.step('lap00'), result)

    def test_refuse_late_join_and_contradictions(self):
        self.assertEqual(self.step('lap01', 'half')['page'], 'lap_unknown')
        self.player = Player()
        self.first()
        self.assertNotIn('keys', self.step('lap01', 'half'))
        self.assertEqual(self.step('lap00')['page'], 'lap_unknown')
        self.player = Player()
        self.first()
        self.assertEqual(self.step('lap01')['page'], 'lap_unknown')

    def test_drop_inputs_on_ambiguous_or_missing_frames(self):
        self.first()
        self.assertNotIn('keys', self.step('lap00', 'lap01'))
        self.assertNotIn('keys', self.step('lap00', total=False))
        self.assertEqual(self.step(active=False)['page'], 'lap_unknown')

    def test_one_lap_never_advances_results(self):
        result = self.step('success', 'best', 'continue', active=False)
        self.assertNotIn('click', result)
        self.assertNotIn('keys', result)
        self.task.config['仅测试首圈'] = False
        self.assertIn('keys', self.step('lap01'))
