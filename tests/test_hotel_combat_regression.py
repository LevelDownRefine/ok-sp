"""旅馆战斗子循环。模拟时钟、视觉命中与输入后端，不连接客户端。"""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.modules import combat, reward_ui


class HotelCombatTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.events = []
        self.window = SimpleNamespace(hwnd=7)
        self.native = SimpleNamespace(hwnd_window=self.window, target=7, size=(1920, 1080), check=Mock())
        executor = SimpleNamespace(feature_set=Mock(), method=SimpleNamespace(hwnd_window=self.window),
                                   check_enabled=Mock(), _last_frame_time=1.)
        self.task = SimpleNamespace(executor=executor, info_set=Mock(), sleep=Mock(), ocr=Mock(),
                                    config={'总超时（秒）': 90, combat.ATTACK: True,
                                            combat.SINGLE: True, '技能 E': True, '大招 Q': True})
        self.image = np.full((1080, 1920, 3), 255, np.uint8)

    def play(self, sequence):
        steps = iter(sequence)
        device = SimpleNamespace(press=lambda k: self.events.append((self.now, 'down', k)),
                                 release=lambda k: self.events.append((self.now, 'up', k)))
        hold = combat.AttackHold(timer_factory=Mock())

        def capture():
            self.now, self.scene = next(steps)
            self.task.executor._last_frame_time += 1
            if self.scene == 'pause':
                self.task.executor.paused = True
            if self.scene == 'focus':
                self.native.check.side_effect = RuntimeError('失焦')
            if self.scene == 'repeat':
                return self.image
            return self.image.copy()  # 真实后端每次采集都分配新缓冲区（#69）

        def hit(frame, features, feature, threshold):
            key = feature.name.removeprefix('sp_auto_combat_')
            if self.scene in ('combat', 'single'):
                if key == 'e_key':
                    return 1768, 897
                if key in ('objective', 'shift', 'e_lit', 'single_active'):
                    return 1, 1
            if self.scene in ('combat', 'clock') and key == 'clock':
                return 1, 1
            if self.scene == 'cinematic' and key == 'cinematic':
                return 1, 1

        def read(frame, task, *region):
            self.assertIsNone(hold.release_call, '战后 OCR 前应已松键')
            return {('win', (790, 225, 1160, 373)): ('战斗胜利',),
                    ('fail', (815, 207, 1104, 279)): ('战斗失败',),
                    ('cards', (1345, 29, 1479, 87)): ('查看催化剂',)}.get((self.scene, region), ())

        self.task.next_frame = capture
        with (patch('time.monotonic', side_effect=lambda: self.now),
              patch.object(combat, 'AttackHold', return_value=hold),
              patch.object(combat, '_controller', return_value=lambda k: (device, k)),
              patch.object(combat, 'send_action', side_effect=AssertionError('不应手动发技能')),
              patch('src.daily_flow.template_match.unique_hit', side_effect=hit),
              patch('src.daily_flow.ocr.read_region_words', side_effect=read)):
            return combat.run_combat(self.task, self.native, SimpleNamespace(assert_valid=Mock()),
                                     SimpleNamespace(assert_clear=Mock()), hotel=True)

    def test_animation_releases_and_requires_two_fresh_combat_frames(self):
        result = self.play([(0, 'combat'), (.05, 'combat'), (.1, 'cinematic'), (7, 'unknown'),
                            (8, 'combat'), (8.05, 'combat'), (8.1, 'win')])
        self.assertIn('胜利横幅', result)
        self.assertEqual(self.events, [(.05, 'down', 'left'), (.1, 'up', 'left'),
                                       (8.05, 'down', 'left'), (8.1, 'up', 'left')])

    def test_clock_alone_extends_wait_without_input_or_authorizing_single_target(self):
        result = self.play([(0, 'combat'), (.05, 'clock'), (13, 'clock'), (14, 'single'),
                            (14.1, 'single'), (14.6, 'combat'), (14.65, 'combat'), (15, 'fail')])
        self.assertIn('失败', result)
        self.assertEqual(self.events, [(14.65, 'down', 'left'), (15, 'up', 'left')])

    def test_handoff_even_when_battle_ended_before_first_capture(self):
        self.assertIn('选卡', self.play([(0, 'cards')]))
        self.assertEqual(self.events, [])

    def test_clock_cannot_keep_unknown_battle_alive_forever(self):
        result = self.play([(0, 'combat'), (.05, 'combat'), (.1, 'clock'), (26, 'clock')])
        self.assertIn('未确认战斗结果', result)
        self.assertEqual(self.events, [(.05, 'down', 'left'), (.1, 'up', 'left')])

    def test_pause_and_lost_focus_release_before_any_further_input(self):
        for ending, reason in (('pause', '暂停'), ('focus', '失焦')):
            with self.subTest(ending=ending):
                self.task.executor.paused = False
                self.events.clear()
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.play([(0, 'combat'), (.05, 'combat'), (.1, ending)])
                self.assertEqual(self.events, [(.05, 'down', 'left'), (.1, 'up', 'left')])

    def test_stall_requires_reconfirmation_and_resize_cannot_hide_duplicate(self):
        self.play([(0, 'combat'), (2, 'combat'), (2.1, 'cards')])
        self.assertEqual(self.events, [])
        self.image = self.image[:720, :1280]
        self.native.size = (1280, 720)
        with self.assertRaisesRegex(RuntimeError, '重复'):
            self.play([(0, 'repeat'), (.05, 'repeat')])
        self.assertEqual(self.events, [])
