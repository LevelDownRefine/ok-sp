"""暗场诊断只认本帧的咖啡控件，不将普通留边画面放行。"""
import unittest
from unittest.mock import patch

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    np = None

from src.vision import (IDENTITY_BOXES, _coffee_anchor, _placeholder, _place,
                        privacy_layout, private_screenshot)


def panel(*keys):
    frame = np.full((1080, 1920, 3), 55, np.uint8)
    frame[-9:, :-2] = 10
    for key in keys:
        x, y, image = _coffee_anchor(key)
        h, w = image.shape[:2]
        frame[y:y+h, x:x+w] = image
    return frame


@unittest.skipIf(np is None, '需要 numpy 和 OpenCV')
class CoffeePrivacyTest(unittest.TestCase):
    def test_dark_panel_and_identity(self):
        for keys in [('beans', 'cups'), ('extras', 'syrup')]:
            frame = panel(*keys, 'next')
            self.assertEqual(privacy_layout(frame)[0], 'uncertain')
            raw = frame.copy()
            out = private_screenshot(frame)
            self.assertTrue(np.array_equal(raw, frame))
            self.assertTrue(np.array_equal(out[:336], raw[:336]))
            self.assertTrue(np.array_equal(out[400:1050, 900:], frame[400:1050, 900:]))
            for l, t, r, b in IDENTITY_BOXES:
                self.assertFalse(out[t:b, l:r].any())

    def test_viewport_and_alpha(self):
        frame = np.zeros((1080, 2560, 4), np.uint8)
        frame[:, 320:2240, :3] = panel('beans', 'cups', 'next')
        frame[..., 3] = 120
        out = private_screenshot(frame)
        self.assertTrue((out[..., 3] == 255).all())
        self.assertFalse(out[:, :320, :3].any())
        self.assertFalse(out[:, 2240:, :3].any())
        self.assertTrue((out[440, 1400, :3] == 55).all())
        self.assertTrue(np.array_equal(out[:336, 320:2240, :3], frame[:336, 320:2240, :3]))
        for box in IDENTITY_BOXES:
            l, t, r, b = _place(box, 320, 0, 1920, 1080)
            self.assertFalse(out[t:b, l:r, :3].any())

    def test_only_control_area_when_partial(self):
        for keys, point in [(('beans', 'cups'), (500, 1500)), (('heat', 'powder'), (600, 1350))]:
            frame = panel(*keys)
            out = private_screenshot(frame)
            self.assertTrue((out[point] == 55).all())
            self.assertFalse(out[:, :1270].any())
            self.assertFalse(out[:120].any())
            self.assertFalse(out[960:].any())

    def test_dark_inner_edges_only_keep_panel(self):
        frame = np.zeros((1200, 1920, 3), np.uint8)
        frame[60:1140] = panel('beans', 'cups', 'next')
        out = private_screenshot(frame)
        self.assertFalse(out[:, :1400].any())
        self.assertTrue((out[560, 1500] == 55).all())
        self.assertFalse(out[900:].any())

    def test_asymmetric_dark_edge_keeps_verified_order_and_panel(self):
        frame = panel('beans', 'cups', 'next', 'wine')
        frame[-5:] = 0
        frame[995:1075, :530] = 255
        out = private_screenshot(frame)
        self.assertTrue(np.array_equal(out[210:340, 155:553], frame[210:340, 155:553]))
        self.assertTrue(np.array_equal(out[150:590, 1440:1850], frame[150:590, 1440:1850]))
        self.assertFalse(out[995:, :530].any())
        self.assertFalse(out[:, 600:1300].any())
        frame[208:345, 148:558] = 135
        self.assertFalse(private_screenshot(frame)[:, :1200].any())
        frame[135:200, 1426:1700] = 0
        self.assertTrue(np.array_equal(private_screenshot(frame), _placeholder(frame)))

    def test_no_reuse_between_frames(self):
        private_screenshot(panel('beans', 'cups', 'next'))
        for keys in [(), ('next',), ('beans', 'syrup', 'next'), ('heat',)]:
            frame = panel(*keys)
            self.assertTrue(np.array_equal(private_screenshot(frame), _placeholder(frame)))

    def test_missing_templates_fail_closed(self):
        frame = panel('beans', 'cups', 'next')
        with patch('src.vision._coffee_anchor', side_effect=OSError):
            self.assertTrue(np.array_equal(private_screenshot(frame), _placeholder(frame)))
