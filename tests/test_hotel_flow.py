import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.daily_flow.modules import hotel
from src.daily_flow.modules.hotel_door import parse_progress
from src.daily_flow.modules.hotel_progress import HotelProgress


def scene(kind, progress=None, tier=None):
    return (kind, progress, tier)


class HotelFlowTests(unittest.TestCase):
    def simulate(self, scenes, *, count=5, lose_on_move=False, config=None, screenshot=None):
        frames = iter(frame for stage in scenes for frame in [stage] * count)
        now = [0]
        actions = []
        window = SimpleNamespace(hwnd=17)
        task = SimpleNamespace(
            config=config or {}, executor=SimpleNamespace(feature_set=object(), method=SimpleNamespace(hwnd_window=window)),
            next_frame=lambda: next(frames, scene('unknown')),
            sleep=lambda n: now.__setitem__(0, now[0]+n),
            check_exit_policy=lambda: None, info_set=Mock(),
        )
        if screenshot is not None:
            task.screenshot = screenshot
        def check():
            if lose_on_move and now[0] > .8:
                raise RuntimeError('lost focus')

        def record(target, guard):
            guard()
            actions.append(target)

        def keys(keys, seconds, check, release_when=None):
            if keys == ('w',):
                self.assertTrue(callable(release_when))
                self.assertLessEqual(seconds, 6.)
                task.sleep(seconds)
            record(keys[0], check)

        native = SimpleNamespace(size=(1920,1080), hwnd_window=window, target=17, check=check,
                                 send_reward_esc=lambda check: record('esc',check),
                                  hotel_scroll=lambda check,n,verify:record(('scroll',n),check) or n,
                                 click_client=lambda label,point,check:record(label,check),
                                  activity_keys=keys,
                                 hotel_turn=lambda direction,check:record(direction,check) or 'turned')
        journal = SimpleNamespace(assert_clear=lambda: None)
        lease = SimpleNamespace(assert_valid=lambda: None)
        entries = {'home':('打开主菜单','esc'), 'menu':('打开城中大事',(449,482)),
                   'list':('下翻活动列表','scroll'), 'hotel':('选择希尔伯特旅馆',(141,952)),
                   'travel':('前往希尔伯特旅馆',(1650,989)), 'wagon':('进入希尔伯特旅馆','f'),
                   'lobby':('选择辉煌岁月层级',(1235,981)), 'tier':('选择难度I',(116,959)),
                   'hard':('登记入住难度III',(1518,988)), 'register':('登记入住难度I',(1518,988))}
        cards = {'c':('选择催化剂',(960,512)), 'cc':('确认催化剂',(1638,989)),
                  'l':('选择礼宾卡',(960,512)), 'lc':('确认礼宾卡',(1638,989))}
        cards.update(l2=cards['l'],lc2=cards['lc'])
        battle = Mock(side_effect=lambda *a, **kw: actions.append('combat') or '返回观察')
        patches = [
            patch.object(hotel, 'FrameGate', return_value=SimpleNamespace(accept=lambda frame,*a,**kw:frame)),
            patch.object(hotel, 'monotonic', side_effect=lambda: now[0]),
            patch.object(hotel, 'check_key_runtime'),
            patch.object(hotel.battle_mode, 'available', return_value=True),
            patch.object(hotel.battle_mode, 'ensure_simple'),
            patch.object(hotel.battle_mode, 'classify', return_value=('in_combat',None)),
            patch.object(hotel.hotel_entry, 'entry_action', side_effect=lambda f,*a: entries.get(f[0])),
            patch.object(hotel.hotel_entry, 'room_start', side_effect=lambda f,*a: f[0]=='start'),
            patch.object(hotel.hotel_cards, 'cards_action', side_effect=lambda f,*a: cards.get(f[0])),
            patch.object(hotel.hotel_cards, 'courtesy_names', side_effect=lambda f,*a:
                         ('弹奏竖琴','开幕鸣铳','鸢盾与骑枪') if f[0].endswith('2') else
                         ('火海流淌','火中锻剑','盾上家徽')),
            patch.object(hotel.hotel_door, 'room_evidence', side_effect=lambda f,*a:f[1:]),
            patch.object(hotel.hotel_door, 'room_prompt', side_effect=lambda f,*a,**kw: f[0] in ('door','turn','hook','lost','seen')),
            patch.object(hotel.hotel_door, 'door_action', side_effect=self.direction),
            patch.object(hotel.hotel_door.DoorTrack, 'follow', side_effect=self.direction),
            patch.object(hotel.hotel_special, 'stop_reason', side_effect=lambda f,*a:
                         '非免费，停止' if f[0]=='paid' else
                         hotel.hotel_special.SOUVENIR_STOP if f[0].startswith('souvenir') else None),
            patch.object(hotel.hotel_special, 'free_souvenir', side_effect=lambda f,*a:
                         {'souvenir':('选择纪念品',(516,580)), 'souvenir_ok':('确认纪念品',(1638,989))}.get(f[0])),
            patch.object(hotel.combat, 'Player', return_value=SimpleNamespace(step=lambda f,*a:
                         {'page':'combat' if f[0]=='battle' else 'unknown'})),
            patch.object(hotel.combat, 'run_combat', battle),
        ]
        for item in patches:
            item.start()
        try:
            message = hotel.run_hotel(task,native,lease,journal)
        finally:
            for item in reversed(patches):
                item.stop()
        if battle.called:
            self.assertTrue(all(not c.kwargs['allow_manual_skills'] for c in battle.call_args_list))
            self.assertTrue(all(c.kwargs['hotel'] for c in battle.call_args_list))
        return message, actions

    @staticmethod
    def direction(frame, *args, **kwargs):
        return {'door':('靠近战斗门','w'), 'turn':('对准战斗门','left_small')}.get(frame[0])

    def test_track_follows_turn_but_never_starts_walk_on_disappearing_prompt(self):
        turn = scene('turn',(1,10),'I')
        door = scene('door',(1,10),'I')
        _, actions = self.simulate([turn]*4+[door]*2+[scene('paid')]*2, count=1)
        self.assertEqual(actions,['left_small','w'])
        _, actions = self.simulate([turn]*4+[door]+[scene('paid')]*2, count=1)
        self.assertEqual(actions,['left_small'])

    def test_stop_hands_raw_frame_to_task_screenshot(self):
        """ok-script 保存时会经 screenshot_processor 遮挡；这里预先遮挡会遮两次。"""
        paid = scene('paid')
        shot = Mock()
        msg, _ = self.simulate([paid], screenshot=shot)
        self.assertIn('停止', msg)
        shot.assert_called_once()
        self.assertEqual(shot.call_args.kwargs['name'], '旅馆待接手')
        # 交出的是本流程读到的帧对象本身（测试帧为元组，预先遮挡会改成数组或报错）。
        self.assertIn(shot.call_args.kwargs['frame'], (paid, scene('unknown')))
        self.assertIs(type(shot.call_args.kwargs['frame']), tuple)

    def test_walking_budget_resets_only_in_new_room(self):
        msg, actions = self.simulate([scene('door',(1,10),'I')]*3)
        self.assertIn('停止移动',msg)
        self.assertEqual(actions,['w','w'])
        _, actions = self.simulate([scene('door',(1,10),'I'),scene('door',(2,10),'I')],count=7)
        self.assertEqual(actions,['w']*4)

    def test_resume_requires_two_new_matches_and_rejects_changed_prompt_or_direction(self):
        action = ('靠近战斗门','w')
        now = [0.]
        task = SimpleNamespace(sleep=lambda n: now.__setitem__(0,now[0]+n))
        def resume(frames, reason='取帧超时'):
            track = SimpleNamespace(portal=None,reason='房号、难度或选门提示变化',
                                    follow=Mock(side_effect=frames))
            with patch.object(hotel,'monotonic',side_effect=lambda:now[0]):
                return hotel._reacquire(task, lambda:(object(),None), track, action, reason)
        self.assertTrue(resume([action,action]))
        self.assertFalse(resume([action,None]))
        self.assertFalse(resume([action,('对准战斗门','left_small')]))
        self.assertFalse(resume([], '门标不唯一'))

    def test_highest_carries_verified_tier_across_rooms_and_blocks_conflict(self):
        mode = {'旅馆难度':'最高'}
        msg, actions = self.simulate([scene('hard')]*4 + [scene('start',(1,9),'III'),scene('battle'),
                    scene('door',(1,9),'III'),scene('battle'),scene('start',(2,9),'II')],config=mode)
        self.assertEqual(actions.count('hotel_登记入住难度III'),1)
        self.assertEqual(actions.count('combat'),2)
        self.assertIn('目标难度 III',msg)
        msg, actions = self.simulate([scene('start',(1,9),'III')],config=mode)
        self.assertIn('最高已解锁',msg)
        self.assertEqual(actions,[])

    def test_retry_only_reversible_operations(self):
        msg, actions = self.simulate([scene('tier')]*22+[scene('register')]*8+[scene('lobby')]*3)
        self.assertEqual(actions,['hotel_选择难度I']*4+['hotel_登记入住难度I'])
        self.assertIn('未重复提交',msg)

    def test_two_distinct_courtesy_sets_in_one_room(self):
        _, act = self.simulate([scene('start',(5,9),'I')] + [
            scene(k) for k in ('l','lc','lc','unknown','l','lc','l2','lc2','l2','lc2','paid')])
        self.assertEqual(act, ['f']+['hotel_选择礼宾卡','hotel_确认礼宾卡']*2)

    def test_list_coordinates_allow_jitter_but_not_another_row(self):
        def item(x,y):
            return None,None,('选择希尔伯特旅馆',(x,y)),None
        self.assertTrue(hotel._same_step(item(141,960),item(146,957)))
        self.assertFalse(hotel._same_step(item(141,960),item(146,862)))

    def test_event_list_scroll_limit_is_in_ticks_and_recognition_stops_it(self):
        msg, actions = self.simulate([scene('list')]*3)
        self.assertIn('停止滚动',msg)
        self.assertEqual(actions, [('scroll',3),('scroll',3),('scroll',2)])
        _, actions = self.simulate([scene('list'),scene('hotel')])
        self.assertEqual(actions, [('scroll',3),('scroll',3),'hotel_选择希尔伯特旅馆'])

    def test_three_rooms_and_persistent_pages_use_one_run(self):
        initial = [scene(k) for k in ('home','menu','travel','wagon','lobby','tier','register')]
        for total in (10,12,15):
            with self.subTest(total=total):
                seen = initial+[scene('start',(1,total),'I'),scene('battle'),scene('battle'),
                                *[scene(k) for k in ('c','cc','cc','l','lc','lc')],
                                scene('door',(1,total),'I'),
                                # Incoming HUD was hidden in the supplied capture.
                                scene('battle'),scene('battle'),scene('c'),scene('cc'),
                                scene('door',(2,total),'I'),scene('battle'),scene('door',(3,total),'I'),
                                scene('paid')]
                message, actions = self.simulate(seen)
                self.assertEqual(actions.count('combat'),3)
                self.assertEqual(actions.count('hotel_确认催化剂'),2)
                self.assertEqual(actions.count('hotel_确认礼宾卡'),1)
                self.assertEqual(actions.count('hotel_登记入住难度I'),1)
                self.assertIn('非免费',message)

    def test_middle_entry_and_last_room_are_not_success(self):
        for total in (10,12,15):
            with self.subTest(total=total):
                result, actions = self.simulate([scene('start',(total,total),'I'),scene('battle'),scene('battle')])
                self.assertEqual(actions,['f','combat'])
                self.assertIn('未核实成功结算',result)

    def test_souvenir_animation_does_not_repeat_or_confirm_paid_dialog(self):
        msg, actions = self.simulate([scene('start',(3,10),'I'), scene('battle'),
                                      scene('souvenir'), scene('souvenir_ok'), scene('souvenir_flying'),
                                      scene('paid')])
        self.assertEqual(actions, ['f','combat','hotel_选择纪念品','hotel_确认纪念品'])
        self.assertIn('非免费',msg)

    def test_one_easy_read_then_missing_difficulty_does_not_authorize_entry(self):
        _,actions = self.simulate([scene('start',(2,10),'I')]+[scene('start',(2,10))]*5
                                  +[scene('battle')]*5, count=1)
        self.assertEqual(actions, [])

    def test_room_mismatch_or_wrong_tier_no_input(self):
        result, actions = self.simulate([scene('start',(1,15),'III')])
        self.assertEqual(actions,[])
        self.assertIn('难度 I',result)
        for bad in ((4,12),(2,15),(1,15)):
            msg, act = self.simulate([scene('door',(2,12),'I'),scene('battle',bad,'I')])
            self.assertNotIn('combat',act)
            self.assertIn('房号',msg)

    def test_unverified_hook_sends_no_turn_or_interaction(self):
        _, actions = self.simulate([scene('hook',(1,12),'I')]*50)
        self.assertEqual(actions, [])

    def test_varying_room_count_uses_confirmed_progress_not_turn_count(self):
        for total in (8, 12, 15):
            r = HotelProgress()
            self.assertFalse(r.observe((total-2,total)))
            self.assertTrue(r.observe((total-2,total)))
            r.door_walked = True
            self.assertFalse(r.observe((total-1,total)))
            self.assertFalse(r.observe(None))
            self.assertFalse(r.observe((total-1,total)))
            self.assertTrue(r.observe((total-1,total)))
            self.assertEqual(r.room,(total-1,total))

    def test_lost_focus_releases_flow_without_dispatch(self):
        with self.assertRaisesRegex(RuntimeError,'lost focus'):
            self.simulate([scene('unknown')]*3+[scene('door',(1,12),'I')],lose_on_move=True)

    def test_progress_is_not_an_enemy_counter_and_requires_two_observations(self):
        self.assertEqual(parse_progress(('进度','10/15','辉煌岁月层级难度I')),(10,15))
        self.assertIsNone(parse_progress(('击败所有敌人','0/6')))
        self.assertIsNone(parse_progress(('进度','16/15','辉煌岁月层级难度I')))
        self.assertIsNone(parse_progress(('进度','2/15','3/15','辉煌岁月层级难度I')))
        r = HotelProgress()
        self.assertFalse(r.observe((1,12)))
        self.assertFalse(r.observe(None))
        self.assertFalse(r.observe((1,12)))
        self.assertTrue(r.observe((1,12)))
        r.door_walked = True
        r.begin_provisional()
        r.sent.add('combat')
        self.assertFalse(r.observe((2,12)))
        self.assertTrue(r.observe((2,12)))
        self.assertIn('combat',r.sent)
        self.assertIsNone(HotelProgress().room)  # New task starts a fresh session.


    def test_lost_door_search_turns_twice_then_waits_for_actual_recovery(self):
        def direction(frame, *args, track=None, **kwargs):
            if frame[0] == 'seen' and track:
                track.kind, track.x, track.y = '战斗门', 834, 133
            if frame[0] == 'door':
                return '靠近战斗门', 'w'
        with patch.object(self, 'direction', side_effect=direction):
            _, actions = self.simulate([scene('seen',(1,8),'I')] +
                                       [scene('lost',(1,8),'I')]*12 +
                                       [scene('door',(1,8),'I'),scene('paid')])
        self.assertEqual(actions, ['left_small','left_small','w'])
