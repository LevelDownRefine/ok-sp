"""旅馆需人工交接的页面；只替换 OCR，不发送键鼠。"""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import numpy as np

from src.daily_flow.modules import hotel_special as special


class HotelSpecialTests(TestCase):
    def setUp(self):
        self.frame = SimpleNamespace(shape=(1080, 1920, 3))
        self.task = SimpleNamespace(ocr=lambda: self.fail('预期通过替身读取'))

    def detect(self, crops):
        with patch.object(special, '_read', side_effect=lambda _f, _t, *r: crops.get(r, ())):
            return special.stop_reason(self.frame, self.task)

    def test_known_pages_only_return_stop_reasons(self):
        for region, word, expected in (
            (special.MODAL_TITLE, '住宿激励', '未领取或放弃'),
            (special.MODAL_TITLE, '客房寻珍', '未提交'),
            (special.BATTLE_TITLE, '战斗失败', '未终止结算或重新挑战'),
            (special.SUMMARY_TITLE, '住宿中止', '不视为通关'),
            (special.ROOM_TITLE, '纪念品选择', '未选择或确认'),
        ):
            with self.subTest(word=word):
                self.assertIn(expected, self.detect({region: (word,)}))

    def test_shop_requires_title_and_purchase_in_independent_regions(self):
        crops = {special.ROOM_TITLE: ('商店',)}
        self.assertIsNone(self.detect(crops))
        crops[(1580, 965, 1743, 1015)] = ('购买',)
        self.assertIn('未购买', self.detect(crops))

    def test_cost_overlay_wins_over_other_titles(self):
        self.assertIn('60/120', self.detect({
            special.MODAL_TITLE: ('住宿激励',), special.SUMMARY_TITLE: ('住宿中止',),
        }))

    def test_unrelated_or_ambiguous_titles_never_report_a_terminal_page(self):
        self.assertIsNone(self.detect({
            special.MODAL_TITLE: ('查看住宿激励',),
            special.BATTLE_TITLE: ('战斗胜利',),
            special.SUMMARY_TITLE: ('住宿中止', '进度'),
            special.ROOM_TITLE: ('随机事件',),
        }))
        self.frame.shape = (720, 1280, 3)
        self.assertIsNone(self.detect({special.MODAL_TITLE: ('住宿激励',)}))


class FreeSouvenirTests(TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.task = SimpleNamespace(ocr=lambda: self.fail('预期通过替身读取'))
        for x in (516, 965, 1413):
            self.frame[780:800, x-4:x+4] = 230
            self.frame[530:630, x-100:x+100] = 200
        self.labels = {
            special.ROOM_TITLE: ('纪念品选择',),
            (1345, 29, 1479, 87): ('查看纪念品',),
            (1660, 955, 1790, 1019): ('确认',),
        }
        self.enterContext(patch.object(special, '_read',
                                       side_effect=lambda _f, _t, *r: self.labels.get(r, ())))

    def read(self):
        return special.free_souvenir(self.frame, self.task)

    def select(self):
        for x in (338,654):
            self.frame[270:403, x:x+9] = 235
        self.frame[960:1016,1580:1848] = (190,220,240)
        self.frame[976:1000, 1679:1699] = 28
        self.labels[(1660,955,1790,1019)] = ('F','确认')

    def test_free_selection_and_confirmation_are_separate(self):
        self.assertEqual(self.read(), ('选择纪念品', (516, 580)))
        self.assertEqual(special.stop_reason(self.frame,self.task), special.SOUVENIR_STOP)
        self.select()
        self.assertEqual(self.read(), ('确认纪念品', (1610, 1008)))
        self.frame[270:403,784:800] = 225
        self.assertIsNone(self.read())

    def test_modal_cost_or_covered_button_never_confirms(self):
        self.select()
        for box, value in ((special.MODAL_TITLE, ('住宿激励',)),
                           (special.MODAL_TITLE, ('客房寻珍',)),
                           ((1550,888,1880,951), ('消耗60',)),
                           ((1660,955,1790,1019), ('F','确认','60'))):
            with self.subTest(box=box, value=value), patch.dict(self.labels,{box:value}):
                self.assertIsNone(self.read())
        self.frame[975:999,1581:1600] = 20
        self.assertIsNone(self.read())

    def test_souvenir_confirmation_requires_clear_cost_area_and_f_key(self):
        self.select()
        with patch.dict(self.labels, {special.CHOICE_LABEL: ('F',)}):
            self.assertIsNone(self.read())
        self.frame[909:930, 1690:1710] = 218
        self.assertIsNone(self.read())
        self.frame[909:930, 1690:1710] = 0
        self.frame[976:1000, 1677:1703] = (190, 220, 240)
        self.assertIsNone(self.read())

    def test_three_cards_flying_out_never_reconfirm(self):
        self.select()
        # 标题和按钮尚未消失，但未选的两张卡片已经变暗。
        self.frame[530:630, 865:1065] = 110
        self.frame[530:630, 1313:1513] = 110
        self.assertIsNone(self.read())

    def test_missing_card_or_transition_no_action(self):
        with patch.dict(self.labels, {(1345,29,1479,87): ()}):
            self.assertIsNone(self.read())
        self.frame[774:804,940:990] = 0
        self.assertIsNone(self.read())
        self.select()
        self.assertIsNone(self.read())
