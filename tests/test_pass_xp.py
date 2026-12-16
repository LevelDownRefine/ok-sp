import unittest
from types import SimpleNamespace

from src.daily_flow.modules.pass_xp import read_pass_xp

try:
    import cv2
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, '需要本地 OpenCV 和 NumPy')
class PassXpTest(unittest.TestCase):
    def detect(self, weekly='本周经验上限：6400/12000', level='15', xp='400/1000'):
        reads = iter([weekly, level, xp])

        def ocr(frame, **kw):
            self.assertEqual(kw, dict(threshold=.75, log=False, screenshot=False))
            self.assertLess(frame.shape[0], 130)
            self.assertLess(frame.shape[1], 540)
            return [SimpleNamespace(name=t) for t in next(reads).split('|')]

        frame = np.zeros((1080, 1920, 3), np.uint8)
        return read_pass_xp(frame, SimpleNamespace(ocr=ocr), False)

    def test_all_three_numbers_required(self):
        self.assertEqual(self.detect(), (15, 400, 6400))
        self.assertEqual(self.detect('本周经验上限:12000/12000', '16', '0/1000'), (16, 0, 12000))
        for kwargs in [dict(weekly='本周经验上限：12001/12000'), dict(weekly='6400/12000'),
                       dict(level='15|16'), dict(xp='400/2000'), dict(xp='1000/1000')]:
            self.assertIsNone(self.detect(**kwargs))
