"""左侧等级行的合成像素与模板替身。测试不依赖任何游戏图片。"""
import unittest

from src.daily_flow.modules.training_level import level_point, read_levels

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, '需要 NumPy')
class TrainingLevelTests(unittest.TestCase):
    def layout(self, selected, highest):
        self.frame = np.full((1080, 1920, 3), 19, dtype=np.uint8)
        self.marks = {}
        for n in range(1, 7):
            _, y = level_point(n)
            self.marks[n, 'tier'] = (216, y-1)
            if n == selected:
                self.marks[n, 'selected'] = (38, y+1)
                self.frame[y-25:y+25, 35:351] = 185
                self.frame[y-11:y+9, 60:66] = 40
                self.frame[y-12:y+11, 111:171:4] = 225
            else:
                self.marks[n, 'row'] = (42, y)
                light = 115 if n <= highest else 52
                self.frame[y-11:y+9, 60:66] = light
                self.frame[y-12:y+11, 111:171:4] = light
                if n > highest:
                    self.marks[n, 'lock'] = (330, y+2)
                    self.frame[y-7:y+11, 320:339] = 81

    def hit(self, key, x, y, r, b, threshold):
        row = round(((y+b)/2-145)/81)+1
        pos = self.marks.get((row, key.removeprefix('training_level_')))
        if pos:
            self.assertTrue(x <= pos[0] < r and y <= pos[1] < b)
        return pos

    def test_selected_and_highest_are_distinct(self):
        for selected, highest in ((1,1), (1,4), (4,4), (3,6), (6,6)):
            with self.subTest(selected=selected, highest=highest):
                self.layout(selected, highest)
                self.assertEqual(read_levels(self.frame, self.hit), (selected, highest))
        self.assertEqual(level_point(1), (210,145))
        self.assertEqual(level_point(4), (210,388))
        self.assertEqual(level_point(6), (210,550))
        for value in (0, 7, True, 1.0):
            with self.assertRaises(ValueError):
                level_point(value)

    def test_not_seeing_lock_is_not_positive_evidence(self):
        self.layout(3, 3)
        del self.marks[4, 'lock']
        y = level_point(4)[1]
        self.frame[y-16:y+17, 310:350] = 19
        self.assertIsNone(read_levels(self.frame, self.hit))
        self.layout(3, 4)
        self.marks[4, 'lock'] = (330, y+2)
        self.assertIsNone(read_levels(self.frame, self.hit))

    def test_partial_or_inconsistent_rows_stop(self):
        for missing in ((2,'tier'), (1,'row'), (3,'selected')):
            self.layout(3,3)
            del self.marks[missing]
            self.assertIsNone(read_levels(self.frame, self.hit))
        self.layout(3,3)
        self.frame[373:408, 315:346] = 0
        self.assertIsNone(read_levels(self.frame, self.hit))
        self.layout(3,3)
        self.frame[132:161, 101:182] = 0
        self.assertIsNone(read_levels(self.frame, self.hit))
        self.layout(3,3)
        self.frame[282:332, 179:349] = 0
        self.assertIsNone(read_levels(self.frame, self.hit))
        self.assertIsNone(read_levels(self.frame[:800], self.hit))

    def test_noncontiguous_unlocks_or_multiple_highlights_stop(self):
        self.layout(3,1)
        self.assertIsNone(read_levels(self.frame, self.hit))
        self.layout(1,4)
        self.frame[272:342] = self.frame[110:180]
        del self.marks[3, 'row']
        self.marks[3, 'selected'] = (38, 308)
        self.assertIsNone(read_levels(self.frame, self.hit))
