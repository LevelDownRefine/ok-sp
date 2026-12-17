"""离线验证识别帧和客户区坐标互相对应，不连接游戏。"""
from types import SimpleNamespace
import unittest

from src.resolution import SUPPORTED, client_point, normalize_frame, supported_size

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    cv2 = None


class ResolutionTests(unittest.TestCase):
    def test_only_exact_client_sizes(self):
        self.assertEqual(SUPPORTED, ((1280, 720), (1600, 900), (1920, 1080),
                                     (2560, 1440), (3840, 2160)))
        for size in (None, 1920, (1920,), (1920, 1080, 3), (1920., 1080),
                     (1366, 768), (1920, 1079), (1024, 576), (1080, 1920)):
            with self.subTest(size=size):
                self.assertFalse(supported_size(size))
                with self.assertRaises(RuntimeError):
                    client_point((960, 540), size)

    def test_client_center_and_edges(self):
        for w, h in SUPPORTED:
            with self.subTest(size=(w, h)):
                self.assertTrue(supported_size((w, h)))
                self.assertEqual(client_point((960, 540), (w, h)), (w // 2, h // 2))
                self.assertEqual(client_point((0, 0), (w, h)), (0, 0))
                x, y = client_point((1919, 1079), (w, h))
                self.assertTrue(w-2 <= x < w and h-2 <= y < h)
        self.assertEqual(client_point((1151, 667), (1280, 720)), (767, 445))

    def test_never_clamp_invalid_points(self):
        for point in (None, (0,), (1, 2, 3), (True, 20), (0, 1.5), (-1, 40),
                      (20, -1), (1920, 0), (0, 1080)):
            with self.subTest(point=point), self.assertRaises(RuntimeError):
                client_point(point, (2560, 1440))

    def test_missing_and_mock_frames(self):
        for frame in (None, SimpleNamespace(shape=(1080, 1920, 3))):
            self.assertIs(normalize_frame(frame), frame)

    @unittest.skipIf(cv2 is None, '需要 OpenCV 和 NumPy')
    def test_reject_unknown_array_size(self):
        for shape in ((768, 1366, 3), (1079, 1920, 3), (0,)):
            with self.subTest(shape=shape), self.assertRaises(RuntimeError):
                normalize_frame(np.zeros(shape, dtype=np.uint8))

    @unittest.skipIf(cv2 is None, '需要 OpenCV 和 NumPy')
    def test_scaled_target_roundtrip_without_mutating_capture(self):
        original = np.zeros((1080, 1920, 3), dtype=np.uint8)
        target = (1151, 667)
        cv2.circle(original, target, 10, (16, 128, 255), -1)
        for size in SUPPORTED:
            with self.subTest(size=size):
                capture = cv2.resize(original, size)
                normalized = normalize_frame(capture)
                self.assertEqual(capture.shape[:2], size[::-1])
                self.assertEqual(normalized.shape, original.shape)
                if size == (1920, 1080):
                    self.assertIs(normalized, capture)
                ys, xs = np.where(normalized[:, :, 2] >= 128)
                found = round(float(xs.mean())), round(float(ys.mean()))
                self.assertEqual(found, target)
                x, y = client_point(found, size)
                np.testing.assert_array_equal(capture[y, x], (16, 128, 255))
