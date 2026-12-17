"""旅馆战后选牌，合成布局和 OCR 替身，不含游戏素材。"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.modules import hotel_cards

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, '需要 NumPy')
class HotelCardsTests(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(ocr=Mock())
        self.words = self.enterContext(patch.object(hotel_cards, '_read'))

    def screen(self, kind, selected=False):
        frame = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        for x in (506, 962, 1416):
            frame[780:797, x-5:x+5] = 192
            height = 60 if kind == '礼宾卡' else 9
            frame[501:501+height, x-105:x+105] = 209
        if selected:
            for x in (796, 1126):
                frame[270:403, x:x+4] = 233
            frame[958:1016, 1560:1870] = (186, 218, 238)
            frame[976:1000, 1679:1699] = 28
        return frame

    def action(self, frame, kind='催化剂', button='确认'):
        self.words.side_effect = [('查看' + kind,), (button,)]
        return hotel_cards.cards_action(frame, self.task)

    def test_each_card_page_requires_its_own_confirmation(self):
        for kind in ('催化剂', '礼宾卡'):
            with self.subTest(kind=kind):
                self.assertEqual(self.action(self.screen(kind), kind),
                                 ('选择' + kind, (960, 512)))
                self.assertEqual(self.action(self.screen(kind, True), kind),
                                 ('确认' + kind, (1638, 989)))

    def test_missing_cards_and_single_card_animation_are_not_actionable(self):
        frame = self.screen('礼宾卡', True)
        frame[:, :695] = 0
        frame[:, 1220:1520] = 0
        self.assertIsNone(self.action(frame, '礼宾卡'))
        self.words.assert_not_called()
        frame = self.screen('催化剂')
        frame[501:576, 810:1110] = 0
        self.assertIsNone(self.action(frame))

    def test_mismatch_obscured_text_and_other_buttons_are_rejected(self):
        for selected in (True, False):
            frame = self.screen('催化剂', selected)
            self.assertIsNone(self.action(frame, '礼宾卡'))
            self.assertIsNone(self.action(frame, '纪念品'))
            for text in ('', 'F', '刷新', '购买', '确认50'):
                self.assertIsNone(self.action(frame, button=text))

    def test_gold_button_alone_or_conflicting_selection_cannot_confirm(self):
        for region in ((270, 403, 784, 812), (270, 403, 1111, 1139),
                       (972, 1005, 1608, 1668), (976, 1000, 1677, 1703),
                       (979, 995, 1766, 1774)):
            frame = self.screen('催化剂', True)
            y, b, x, r = region
            frame[y:b, x:r] = 0
            self.assertIsNone(self.action(frame))
        frame = self.screen('礼宾卡', True)
        frame[270:403, 345:351] = 235
        self.assertIsNone(self.action(frame, '礼宾卡'))

    def test_blank_wrong_size_and_missing_reader(self):
        frame = self.screen('催化剂')
        for bad in (None, frame[:, :1680], frame[:, :, 0], np.zeros_like(frame)):
            self.assertIsNone(self.action(bad))
        self.assertIsNone(hotel_cards.cards_action(frame, None))
        self.words.assert_not_called()
