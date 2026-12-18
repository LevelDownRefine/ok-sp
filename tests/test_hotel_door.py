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
                       (30,108,395,281):('1/12','进度','250','辉煌岁月层级难度III') }
        self.task = SimpleNamespace(ocr=Mock(return_value=[]))
        self.enterContext(patch.object(hotel_door, '_read', side_effect=lambda f,t,*b:self.words.get(b,())))

    def marker(self, center, text='战斗'):
        self.frame[200:220,center-20:center] = 220
        self.frame[200:220,center:center+20] = (50,50,180)
        return SimpleNamespace(name=text,x=center-340,y=110,width=40,height=26)

    def test_prompt_without_visible_target_is_not_navigation(self):
        self.assertTrue(hotel_door.room_prompt(self.frame,self.task))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_cropped_line_recovers_missing_or_truncated_tier(self):
        for wide in ('辉煌岁月层级难度', '辉煌岁月层级难度I'):
            self.words[(30,108,395,281)] = ('进度', '2/15', '400', wide)
            self.words[(28,235,410,280)] = ('辉煌岁月层级', '难度III')
            self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((2,15),'III'))

    def test_close_door_crop_recovers_hard_tier_but_never_grants_easy_alone(self):
        self.words[(30,108,395,281)] = ('4/12', '进度', '470', '辉煌岁月层级难度')
        self.words[(28,235,410,280)] = ('辉煌岁月层级难度',)
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((4,12),'III'))
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((4,12),None))

    def test_trailing_text_cannot_hide_a_hard_tier(self):
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度III', '其他')
        self.words[(28,235,410,280)] = self.words[(50,238,370,276)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),'III'))
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度川')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),None))
        self.words[(30,108,395,281)] = ('进度', '3/10', '辉煌岁月层级难度I')
        self.words[(30,240,290,275)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((3,10),'III'))

    def test_difficulty_one_needs_two_matching_reads_and_valid_progress(self):
        self.words[(30,108,395,281)] = ('进度1/10', '辉煌岁月层级难度I')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),None))
        self.words[(28,235,410,280)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),'I'))
        self.words[(30,108,395,281)] = ('1/10', '进度', '辉煌岁月层级难度')
        self.words[(50,238,370,276)] = ('辉煌岁月层级难度III',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),None))
        self.words[(50,238,370,276)] = ('辉煌岁月层级难度I',)
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), ((1,10),'I'))
        self.words[(30,108,395,281)] = ('进度', '辉煌岁月层级难度I')
        self.assertEqual(hotel_door.room_evidence(self.frame,self.task), (None,None))

    def test_centered_battle_door_advances(self):
        self.task.ocr.return_value = [self.marker(958)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('靠近战斗门','w'))

    def tracking_hud(self):
        self.frame[150:180,60:90:4] = 220
        self.frame[245:270,60:260:5] = 205
        self.frame[295:320,80:300:6] = 215

    def test_tracker_requires_same_room_prompt_and_unique_centered_marker(self):
        self.task.ocr.return_value = [self.marker(958)]
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        action = hotel_door.door_action(self.frame,self.task,track=track)
        self.assertEqual(track.follow(self.frame), action)
        for start, end in ((140,185),(240,270),(290,325)):
            changed = self.frame.copy()
            changed[start:end,:320] = 0
            self.assertIsNone(track.follow(changed))
        moved = self.frame.copy()
        moved[:,320:] = np.roll(moved[:,320:], 55, axis=1)
        self.assertIsNone(track.follow(np.maximum(moved, self.frame)))
        self.assertEqual(track.follow(moved), action)
        moved[:,320:] = np.roll(moved[:,320:], 60, axis=1)
        self.assertEqual(track.follow(moved), ('对准战斗门','right_small'))
        moved[:,320:] = 0
        self.assertIsNone(track.follow(moved))
        self.assertEqual(self.task.ocr.call_count,1)

    def test_existing_battle_door_keeps_w_on_small_drift_only(self):
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(1035)]
        going = ('靠近战斗门', 'w')
        track = hotel_door.DoorTrack()
        self.assertEqual(hotel_door.door_action(self.frame, self.task, track=track), going)
        shifted = self.frame.copy()
        shifted[:,320:] = np.roll(shifted[:,320:], 28, axis=1)
        self.assertEqual(track.follow(shifted,walking=True), going)
        self.assertEqual(track.follow(shifted), ('对准战斗门', 'right_small'))
        farther = self.frame.copy()
        farther[:,320:] = np.roll(farther[:,320:], 55, axis=1)
        self.assertNotEqual(track.follow(farther, walking=True), going)
        missing = shifted.copy()
        missing[:,320:] = 0
        self.assertIsNone(track.follow(missing, walking=True))
        changed = shifted.copy()
        changed[:,:320] = 0
        self.assertIsNone(track.follow(changed, walking=True))

    def test_close_centered_label_can_reacquire_without_recognizing_hook(self):
        # User's near-door frame: centered label is around normalized Y=112.
        self.frame[73:95, 977:997] = 220
        self.frame[73:95, 997:1017] = (50,50,180)
        word = SimpleNamespace(name='战斗',x=997-320-22,y=112-65,width=44,height=24)
        hook = SimpleNamespace(**{**vars(word), 'name':'钩索'})
        self.task.ocr.side_effect = [[], [], [word], [], [], [hook], [], [], [word]]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近战斗门','w'))
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.frame[73:95, 977:1017] = 0
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_walk_scales_original_text_and_stops_on_hidden_or_duplicate_marker(self):
        import cv2
        self.tracking_hud()
        self.task.ocr.return_value = [self.marker(960)]
        cv2.putText(self.frame, 'AB', (943,268), cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2)
        track = hotel_door.DoorTrack()
        action = hotel_door.door_action(self.frame,self.task,track=track)
        for scale in (1., 1.08, 1.16, 1.24, 1.32, 1.4):
            fresh = self.frame.copy()
            fresh[:,320:] = 0
            text = cv2.resize(self.frame[250:274,937:983], None, fx=scale, fy=scale)
            start = 960-text.shape[1]//2
            fresh[250:250+text.shape[0],start:start+text.shape[1]] = text
            self.assertIsNone(track.follow(fresh,walking=True))
            fresh[200:220,940:980] = self.frame[200:220,940:980]
            self.assertEqual(track.follow(fresh,walking=True),action)
        fresh[:,1000:1070] = fresh[:,925:995]
        self.assertIsNone(track.follow(fresh,walking=True))
        self.assertEqual(track.reason, '门标不唯一')

    def test_close_portal_needs_hud_both_sides_and_short_deadline(self):
        self.tracking_hud()
        self.frame[181:202,850:1070] = (60,95,126)
        self.frame[220:320,820:850] = self.frame[220:320,1070:1100] = (20,35,100)
        track = hotel_door.DoorTrack()
        track.lock(self.frame,960,200,'战斗门')
        self.assertIsNone(track.follow(self.frame,walking=True))
        track.portal = hotel_door._portal(self.frame,960,180)
        self.assertIsNotNone(track.portal)
        track.portal_until = 5
        with patch.object(hotel_door,'monotonic',return_value=4.9):
            self.assertIsNone(track.follow(self.frame))
            self.assertEqual(track.follow(self.frame,walking=True),('靠近战斗门','w'))
            for region in ((220,320,820,850),(180,205,850,1070),(290,325,0,320)):
                t,b,l,r = region
                changed = self.frame.copy()
                changed[t:b,l:r] = 0
                self.assertIsNone(track.follow(changed,walking=True))
        with patch.object(hotel_door,'monotonic',return_value=5.1):
            self.assertIsNone(track.follow(self.frame,walking=True))

    def test_split_prompt_requires_exact_text_and_a_remaining_room(self):
        self.words[(20,280,510,335)] = ('选择一扇门', '进入下一房间')
        for total in (9, 12, 17):
            self.words[(30,108,395,281)] = ('进度', f'{total-1}/{total}', '辉煌岁月层级难度III')
            self.assertTrue(hotel_door.room_prompt(self.frame,self.task))
            self.assertFalse(hotel_door.room_prompt(self.frame,self.task,progress=(total,total)))
        self.words[(20,280,510,335)] += ('其他',)
        self.assertFalse(hotel_door.room_prompt(self.frame,self.task))

    def test_enemy_counter_does_not_replace_missing_room_number(self):
        self.assertIsNone(hotel_door.parse_progress(('进度','击败所有敌人','2/6','辉煌岁月层级难度III')))
        self.assertIsNone(hotel_door.parse_progress(('本周进度','2/6','辉煌岁月层级难度III')))

    def test_elite_battle_door_beside_shop_does_not_use_interaction(self):
        self.task.ocr.return_value = [self.marker(675,'补给商店'),self.marker(1058,'精英战斗')]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','right_small'))
        self.task.ocr.return_value = [self.marker(850,'补给商店'), self.marker(960,'F钩索')]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_distant_battle_door_relocated_among_hard_door_and_reward(self):
        # 全宽读数漏掉远处的右门，第二次 OCR 坐标相对于局部裁区。
        wide = [self.marker(820,'战斗·困难'), self.marker(998,'住宿激励')]
        target = self.marker(1093)
        target.x -= 30
        target.y += 20
        self.task.ocr.side_effect = [wide, [target]]
        self.assertEqual(hotel_door.door_action(self.frame,self.task), ('对准战斗门','right_small'))

    def test_high_door_left_and_right_reacquire_with_exact_icon(self):
        self.tracking_hud()
        for x, side in ((720, 'left_small'), (1200, 'right_small')):
            with self.subTest(x=x):
                frame = self.frame.copy()
                frame[103:128,x-20:x] = 220
                frame[103:128,x:x+20] = (50,50,180)
                word = SimpleNamespace(name='战斗',x=x-340,y=133-65,width=40,height=23)
                self.task.ocr.side_effect = None
                self.task.ocr.return_value = [word]
                self.assertEqual(hotel_door.door_action(frame,self.task),('对准战斗门',side))
                frame[103:128,x-20:x+20] = 0
                self.assertIsNone(hotel_door.door_action(frame,self.task))

    def test_multiple_doors_keep_selected_target_until_room_reset(self):
        self.tracking_hud()
        off = self.marker(703)
        close = self.marker(986)
        track = hotel_door.DoorTrack()
        self.task.ocr.return_value = [off, close]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近战斗门','w'))
        self.assertEqual(track.x,986)
        self.task.ocr.return_value = [close,off]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track),('靠近战斗门','w'))
        self.task.ocr.return_value = [off]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.door_stage, "只看到其他门，原锁定门不在局部")
        self.assertEqual(track.door_counts, (1, 0))
        self.assertEqual(track.x,986)
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=hotel_door.DoorTrack()),
                         ('对准战斗门','left_small'))

    def test_two_battle_markers_are_ambiguous(self):
        self.task.ocr.return_value = [self.marker(840),self.marker(1080)]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

    def test_supply_door_requires_separate_marker_and_yields_to_battle(self):
        shop = SimpleNamespace(name='补给商店', x=590, y=110, width=80, height=26)
        self.frame[209:224,942:960] = (200,120,80)
        self.frame[225:238,942:960] = 210
        self.task.ocr.return_value = [shop]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))
        self.frame[211:220,991:1002] = (155,55,120)
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近补给门','w'))
        self.task.ocr.return_value = [shop, self.marker(740)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('对准战斗门','left_small'))

    def test_warm_wall_is_not_a_red_battle_icon(self):
        self.task.ocr.return_value = [self.marker(960)]
        self.frame[200:220,960:980] = (35,90,160)
        self.assertIsNone(hotel_door.door_action(self.frame,self.task))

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


    def test_ocr_miss_only_recovers_prior_battle_door_for_small_turn(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        self.task.ocr.return_value = [self.marker(834)]
        self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track)[1], 'left_small')
        self.task.ocr.return_value = []
        for _ in range(2):
            self.assertEqual(hotel_door.door_action(self.frame,self.task,track=track)[1], 'left_small')
            self.assertEqual(track.door_stage, '局部补读找回同门')
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.task.ocr.return_value = [self.marker(834)]
        self.assertIsNotNone(hotel_door.door_action(self.frame,self.task,track=track))
        centered = self.frame.copy()
        centered[:,320:] = np.roll(centered[:,320:], 62, axis=1)
        self.task.ocr.return_value = []
        self.assertIsNone(hotel_door.door_action(centered,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.x,896)

    def test_ocr_miss_does_not_fallback_to_other_door_or_changed_hud(self):
        self.tracking_hud()
        track = hotel_door.DoorTrack()
        door = self.marker(834)
        self.task.ocr.return_value = [door]
        hotel_door.door_action(self.frame,self.task,track=track)
        self.task.ocr.return_value = [self.marker(1140)]
        self.assertIsNone(hotel_door.door_action(self.frame,self.task,track=track))
        self.assertTrue(track.block_search)
        self.assertEqual(track.template_reads,0)
        self.task.ocr.return_value = []
        frame = self.frame.copy()
        frame[150:180,:320] = 0
        self.assertIsNone(hotel_door.door_action(frame,self.task,track=track))


    def test_real_near_door_anchor_can_be_below_previous_105_pixel_floor(self):
        # The real frame has OCR y=98 (game client coordinates), off center.
        x, y = 892, 98
        self.frame[49:92,x-20:x] = 220
        self.frame[49:92,x:x+20] = (50,50,180)
        word = SimpleNamespace(name='战斗',x=x-340,y=y-65,width=40,height=24)
        self.task.ocr.side_effect = [[], [], [word]]
        self.assertEqual(hotel_door.door_action(self.frame,self.task),('靠近战斗门','w'))
