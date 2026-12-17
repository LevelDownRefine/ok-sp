"""旅馆选门导航的核心分支；不发送实际输入。"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.modules import hotel_door


class HotelDoorTest(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080,1920,3), dtype=np.uint8)
        self.words = { (20,280,510,335):('选择一扇门进入下一房间',),
                       (36,113,300,281):('1/12','进度','250','辉煌岁月层级难度III') }
        self.task = SimpleNamespace(ocr=Mock(return_value=[]))
        self.enterContext(patch.object(hotel_door, '_read', side_effect=lambda f,t,*b:self.words.get(b,())))

    def marker(self, center, text='战斗'):
        self.frame[200:220,center-20:center] = 220
        self.frame[200:220,center:center+20] = (50,50,180)
        return SimpleNamespace(name=text,x=center-340,y=110,width=40,height=26)

    def test_prompt_without_visible_target_is_not_navigation(self):
        self.assertTrue(hotel_door.room_prompt(self.frame,self.task))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_centered_battle_door_advances_one_step(self):
        self.task.ocr.return_value = [self.marker(958)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('靠近战斗门','w'))

    def test_near_left_door_uses_small_correction_and_ignores_hook(self):
        self.task.ocr.return_value = [self.marker(729),self.marker(1170,'F钩索')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','left_small'))

    def test_battle_door_wins_over_random_event(self):
        self.task.ocr.return_value = [self.marker(783),self.marker(960,'随机事件')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','left_small'))

    def test_far_right_door_turns_but_never_sends_hook_key(self):
        self.task.ocr.return_value = [self.marker(1530)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','right'))

    def test_no_prompt_or_visual_marker_stops_navigation(self):
        self.task.ocr.return_value = [SimpleNamespace(name='战斗',x=618,y=110,width=40,height=26)]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.task.ocr.return_value = [self.marker(958)]
        self.words[(20,280,510,335)] = ('击败全部敌人',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
