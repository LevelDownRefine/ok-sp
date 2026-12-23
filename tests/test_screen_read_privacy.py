"""诊断 OCR/预览路径必须复用框架 blur_area 保护 UID，不暴露给可复制文本。"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:
    np = None

from src.config import blur_area
from src.tasks import PreviewTask as preview_module
from src.tasks import ScreenReadTask as module


@unittest.skipIf(np is None, '需要 NumPy')
class ScreenReadPrivacyTests(unittest.TestCase):
    def test_ocr_and_preview_receive_blurred_frame(self):
        # 合成 1920x1080 帧，UID 区域填满高亮标记；原始帧不得被改写。
        frame = np.full((1080, 1920, 3), 40, np.uint8)
        uid = (30, 1045, 240, 1078)
        frame[uid[1]:uid[3], uid[0]:uid[2]] = (255, 255, 255)
        raw = frame.copy()

        ocr_input = []
        emitted = []
        task = module.ScreenReadTask.__new__(module.ScreenReadTask)
        task.config = {'最低置信度（%）': 60, '同时预览截图': True}
        task.info_set = lambda *_args: None
        task.log_info = lambda *_args: None
        task.log_error = lambda *_args: None
        task.next_frame = lambda: frame
        task.ocr = lambda frame=None, **_kw: (ocr_input.append(frame), [])[1]

        fake_og = SimpleNamespace(
            config={'blur_area': blur_area},
            global_config=None,
            my_app=SimpleNamespace(ready=SimpleNamespace(emit=lambda *a: emitted.append(a))),
        )
        with patch.object(module, 'og', fake_og):
            task.run()

        # 原始帧未被改写
        self.assertTrue(np.array_equal(frame, raw))
        self.assertEqual(len(ocr_input), 1)
        self.assertEqual(len(emitted), 1)
        ocr_frame, preview = ocr_input[0], emitted[0][0]
        self.assertIsNotNone(preview)
        # 交给 OCR 和预览的帧，UID 区都不应保留原始白色标记
        self.assertLess(int(ocr_frame[uid[1]:uid[3], uid[0]:uid[2]].max()), 200,
                        'OCR 输入帧的 UID 区应已被模糊')
        self.assertTrue(np.array_equal(ocr_frame, preview),
                        '预览帧应与 OCR 输入一致，同样已脱敏')
        # 非 UID 区域应保持不变
        self.assertTrue(np.array_equal(ocr_frame[:1000], raw[:1000]))


@unittest.skipIf(np is None, '需要 NumPy')
class PreviewTaskPrivacyTests(unittest.TestCase):
    def test_preview_receives_blurred_frame(self):
        frame = np.full((1080, 1920, 3), 40, np.uint8)
        uid = (30, 1045, 240, 1078)
        frame[uid[1]:uid[3], uid[0]:uid[2]] = (255, 255, 255)
        raw = frame.copy()

        emitted = []
        task = preview_module.PreviewTask.__new__(preview_module.PreviewTask)
        task.config = {'保存到截图目录': False}
        task.info_set = lambda *_args: None
        task.log_info = lambda *_args: None
        task.log_error = lambda *_args: None
        task.next_frame = lambda: frame
        task.screenshot = lambda *_args, **_kw: self.fail('未开启保存到截图目录')

        fake_og = SimpleNamespace(
            config={'blur_area': blur_area},
            global_config=None,
            my_app=SimpleNamespace(ready=SimpleNamespace(emit=lambda *a: emitted.append(a))),
        )
        with patch.object(preview_module, 'og', fake_og):
            task.run()

        self.assertTrue(np.array_equal(frame, raw), '原始帧不得被改写')
        self.assertEqual(len(emitted), 1)
        preview = emitted[0][0]
        self.assertIsNotNone(preview)
        self.assertLess(int(preview[uid[1]:uid[3], uid[0]:uid[2]].max()), 200,
                        '预览帧的 UID 区应已被模糊')
        self.assertTrue(np.array_equal(preview[:1000], raw[:1000]))


if __name__ == '__main__':
    unittest.main()