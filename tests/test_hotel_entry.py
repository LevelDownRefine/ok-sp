import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np

from src.daily_flow.modules import hotel_entry as entry


class HotelEntryTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080,1920,3),np.uint8)
        self.task = SimpleNamespace(ocr=Mock(return_value=[]))
        self.words = {}
        self.enterContext(patch.object(entry,'_text',side_effect=lambda f,t,b:self.words.get(b,'')))

    def read(self):
        return entry.entry_action(self.frame,self.task,lambda *a,**k:None)

    def test_lobby_requires_hotel_layer_and_weekly_context(self):
        self.words[(100,29,297,98)] = entry.HOTEL
        self.words[(1115,947,1350,1011)] = entry.LAYER
        self.assertIsNone(self.read())
        self.words[(72,285,235,356)] = '每周报酬1700/3000'
        self.assertEqual(self.read(),('选择辉煌岁月层级',(1235,981)))

    def test_register_requires_exact_selected_I_not_III(self):
        self.words.update({(100,29,297,98):entry.HOTEL+entry.LAYER,
                          (1430,97,1650,138):entry.LAYER,
                          (1539,953,1742,1026):'登记入住',
                          (119,955,279,1008):'难度I',
                          (1430,139,1580,177):'难度III'})
        self.frame[969:1007,1515:1770] = 230
        self.assertEqual(self.read(),('选择简单难度I',(182,982)))
        self.words[(1430,139,1580,177)] = '难度I'
        self.assertEqual(self.read(),('选择简单难度I',(182,982)))
        self.frame[926:934,150:158] = 235
        self.assertEqual(self.read(),('登记入住难度I',(1638,989)))
        self.frame[:] = 0
        self.assertNotEqual(self.read(),('登记入住难度I',(1638,989)))
        self.frame[969:1007,1515:1770] = 230
        self.words[(119,955,279,1008)] = '难度IV'
        self.assertIsNone(self.read())

    def test_first_room_f_requires_progress_target_and_matching_hotel_layer(self):
        self.words.update({(1050,537,1300,590):'开启战斗',(913,533,983,599):'F',
                          (49,111,160,187):'进度1/12',
                          (50,238,370,276):entry.LAYER+'难度III',
                          (72,287,365,328):'与目标交互后开启战斗'})
        self.assertEqual(self.read(),('第一房开启战斗','f'))
        for box in ((913,533,983,599),(49,111,160,187),(50,238,370,276),(72,287,365,328)):
            old = self.words.pop(box)
            self.assertIsNone(self.read())
            self.words[box] = old
        self.words[(49,111,160,187)] = '进度11/12'
        self.assertIsNone(self.read())
        self.words[(49,111,160,187)] = '进度1/12'
        self.words[(1050,537,1300,590)] = '钩索'
        self.assertIsNone(self.read())

    def test_activity_list_uses_ocr_position_and_only_scrolls_observed_upper_list(self):
        self.words[(103,43,241,91)] = '城中大事'
        self.task.ocr.return_value = [SimpleNamespace(name=entry.HOTEL,x=10,y=420,width=180,height=30)]
        self.assertEqual(self.read(),('选择希尔伯特旅馆',(174,573)))
        self.task.ocr.return_value = [SimpleNamespace(name='十四日推演'),SimpleNamespace(name='开幕签到')]
        self.assertEqual(self.read(),('下翻活动列表','scroll'))
        self.task.ocr.return_value = [SimpleNamespace(name='未知活动')]
        self.assertIsNone(self.read())

    def test_nearby_hotel_f_and_unknown_pages_have_distinct_results(self):
        self.words[(1050,537,1300,590)] = entry.HOTEL
        self.assertIsNone(self.read())
        self.words[(913,533,983,599)] = 'F'
        self.assertEqual(self.read(),('进入希尔伯特旅馆','f'))
        self.assertIsNone(entry.entry_action(np.zeros((720,1280,3),np.uint8),self.task,Mock()))
