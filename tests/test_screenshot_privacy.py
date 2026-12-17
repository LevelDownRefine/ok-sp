"""只检查诊断输出，不用用户画面或真实游戏。"""
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from src.config import build_config


class ScreenshotPrivacyTest(TestCase):
    def test_framework_save_processor_masks_known_regions_without_mutating_capture(self):
        for width, height, channels in ((1920, 1080, 3), (1280, 720, 4), (2560, 1440, 3)):
            with self.subTest(width=width, height=height, channels=channels):
                frame = np.full((height, width, channels), 211, np.uint8)
                masked = build_config('test.exe')['screenshot_processor'](frame)
                for x, y in ((110, 1055), (600, 220), (1780, 55)):
                    pixel = masked[y*height//1080, x*width//1920]
                    self.assertTrue((pixel[:3] == 0).all())
                    if channels == 4:
                        self.assertEqual(pixel[3], 255)
                self.assertTrue((masked[height//2, width//2] == 211).all())
                self.assertTrue((frame == 211).all())

    def test_screen_read_uses_masked_pixels_and_disables_ocr_logging(self):
        frame = np.full((1080, 1920, 3), 211, np.uint8)
        ok, kit = ModuleType('ok'), ModuleType('ok.ui.qt.kit')
        ok.BaseTask = object
        emit = Mock()
        ok.og = SimpleNamespace(my_app=SimpleNamespace(ready=SimpleNamespace(emit=emit)))
        kit.icon = lambda name: name
        with patch.dict(sys.modules, {'ok': ok, 'ok.ui.qt.kit': kit}):
            path = Path(__file__).resolve().parents[1] / 'src/tasks/ScreenReadTask.py'
            spec = importlib.util.spec_from_file_location('privacy_screen_read', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

        def ocr(*, frame, threshold, log, screenshot):
            self.assertFalse(log)
            self.assertFalse(screenshot)
            self.assertTrue((frame[1055, 110] == 0).all())
            self.assertTrue((frame[540, 960] == 211).all())
            return [SimpleNamespace(name='测试画面')]

        task = SimpleNamespace(config={'最低置信度（%）': 60, '同时预览截图': False},
                               next_frame=lambda: frame, ocr=ocr, info_set=Mock(), log_info=Mock())
        module.ScreenReadTask.run(task)
        emit.assert_called_once_with(None, '测试画面')
        self.assertTrue((frame == 211).all())
