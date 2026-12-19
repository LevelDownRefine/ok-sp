"""旅馆战后选牌，合成布局和 OCR 替身，不含游戏素材。"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.modules import hotel_cards, hotel_special

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, '需要 NumPy')
class HotelCardsTests(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(ocr=Mock())
        self.words = self.enterContext(patch.object(hotel_cards, '_read'))
        self.labels = {}
        self.enterContext(patch.object(hotel_special, '_read',
                                       side_effect=lambda _f, _t, *r: self.labels.get(r, ())))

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

    def action(self, frame, kind='催化剂', button='确认', *, title=None):
        self.words.return_value = ('查看' + kind,)
        self.labels[hotel_special.ROOM_TITLE] = (title or kind + '选择',)
        self.labels[hotel_special.CHOICE_LABEL] = (button,)
        return hotel_cards.cards_action(frame, self.task)

    def test_each_card_page_requires_its_own_confirmation(self):
        for kind in ('催化剂', '礼宾卡'):
            with self.subTest(kind=kind):
                self.assertEqual(self.action(self.screen(kind), kind),
                                 ('选择' + kind, (960, 512)))
                self.assertEqual(self.action(self.screen(kind, True), kind, 'F确认'),
                                 ('确认' + kind, (1610, 1008)))

    def test_cursor_after_confirmation_leaves_next_gray_button_readable(self):
        frame = self.screen('催化剂', True)
        _, (x, y) = self.action(frame, '催化剂', 'F确认')
        frame[y-4:y+5, x-4:x+5] = 40
        self.assertIsNone(self.action(frame, '催化剂', 'F确认'))
        next_page = self.screen('礼宾卡')
        next_page[y-2:y+28, x-2:x+27] = 230
        self.assertEqual(self.action(next_page, '礼宾卡'), ('选择礼宾卡', (960, 512)))

    def test_gold_courtesy_hover_is_not_another_selection(self):
        for selected in (False, True):
            frame = self.screen('礼宾卡', selected)
            # 金边像素很多，近白色花纹只覆盖部分行；不按卡名或稀有度选择。
            for x in (350, 665, 1250, 1580):
                frame[270:403, x:x+5] = (190, 228, 250)
                frame[295:335, x:x+5] = 235
            self.assertEqual(self.action(frame, '礼宾卡', 'F确认' if selected else '确认'),
                             ('确认礼宾卡', (1610, 1008)) if selected else ('选择礼宾卡', (960, 512)))
            frame[270:403, 350:355] = 235
            self.assertIsNone(self.action(frame, '礼宾卡', 'F确认' if selected else '确认'))

    def test_covered_label_wrong_page_or_cost_blocks_both_kinds(self):
        for kind in ('礼宾卡', '催化剂'):
            frame = self.screen(kind, True)
            for text in ('F', '确认', 'F确认60', 'F购买'):
                self.assertIsNone(self.action(frame, kind, text))
            self.assertIsNone(self.action(frame, kind, 'F确认', title='纪念品选择'))
            for area, label in ((hotel_special.MODAL_TITLE, '住宿激励'),
                                (hotel_special.MODAL_TITLE, '客房寻珍'),
                                (hotel_special.CHOICE_COST, '消耗60')):
                with patch.dict(self.labels, {area: (label,)}):
                    self.assertIsNone(self.action(frame, kind, 'F确认'))
                    self.assertIsNone(self.action(self.screen(kind), kind))
            frame[915:930, 1660:1675] = 222
            self.assertIsNone(self.action(frame, kind, 'F确认'))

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
            self.assertIsNone(self.action(frame, button='F确认'))
        frame = self.screen('礼宾卡', True)
        frame[270:403, 345:351] = 235
        self.assertIsNone(self.action(frame, '礼宾卡', 'F确认'))

    def test_blank_wrong_size_and_missing_reader(self):
        frame = self.screen('催化剂')
        for bad in (None, frame[:, :1680], frame[:, :, 0], np.zeros_like(frame)):
            self.assertIsNone(self.action(bad))
        self.assertIsNone(hotel_cards.cards_action(frame, None))
        self.words.assert_not_called()
