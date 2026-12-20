"""#20 骑术跑偏、漏标和撞停后的找回。合成画面与模拟识别结果，不连接游戏。"""
import unittest
from unittest.mock import patch

try:
    import numpy as np
    from src.daily_flow.modules import riding
    from src.daily_flow.modules.riding import (LOST_LIMIT, LOST_START, STALL_FLIP, STALL_LIMIT,
                                                STALL_START, Player)
except ModuleNotFoundError as error:
    if error.name not in ('numpy', 'cv2'):
        raise
    np = None

RACE = ('laps', 'time', 'hoof', 'shift', 'ms')
NONE = ((0, 0), (0, 0), (-1, -1))           # 无路标、无护栏
RIGHT_SIGN = ((40, 1), (0, 0), (-1, -1))    # 正前方红色右转路标
LEFT_SIGN = ((40, -1), (0, 0), (-1, -1))
CENTERED = ((0, 0), (0, 0), (120, 360))     # 两侧护栏居中


@unittest.skipIf(np is None, '需要 OK 便携包中的视觉库')
class RidingRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        bar = self.frame[1034:1041, 787:1134]
        bar[:] = (165, 220, 144)  # 满能量条，便于确认恢复期间不加速
        bar[:, 265:] = (248, 252, 250)
        self.player = Player()

    def step(self, course, *extra):
        def find(name, x, y, r, b, threshold=.90):
            if name[5:] in RACE + extra:
                return ((x + r) // 2, (y + b) // 2)
        with patch.object(riding, '_course', return_value=course):
            return self.player.step(self.frame, None, find)

    def test_normal_race_to_finish(self):
        results = [self.step(c) for c in (CENTERED, RIGHT_SIGN, CENTERED, LEFT_SIGN, CENTERED) * 4]
        self.assertTrue(all(r['page'] == 'race' for r in results))
        self.assertTrue(any('d' in r['keys'] for r in results))
        self.assertTrue(any('a' in r['keys'] for r in results))
        self.assertFalse(any('找回' in r['label'] or '脱困' in r['label'] for r in results))
        with patch.object(riding, '_course', return_value=NONE):
            finish = self.player.step(self.frame, None, lambda name, *a, **k: (1, 1) if name == 'ride_finish' else None)
        self.assertEqual(finish['page'], 'finish')
        self.assertNotIn('keys', finish)

    def test_off_course_turns_back_toward_last_sign_then_resumes(self):
        self.step(RIGHT_SIGN)
        early = [self.step(NONE) for _ in range(LOST_START - 1)]
        self.assertTrue(all(r['keys'][:1] == ('w',) and 'd' not in r['keys'] for r in early))
        found = self.step(NONE)
        self.assertEqual(found['page'], 'race')
        self.assertIn('跑偏找回', found['label'])
        self.assertIn('d', found['keys'])
        self.assertNotIn('shift', found['keys'])  # 找回期间不加速
        back = self.step(CENTERED)
        self.assertNotIn('找回', back['label'])
        self.assertEqual(self.player.lost, 0)

    def test_missed_sign_uses_latest_confirmed_direction(self):
        self.step(RIGHT_SIGN)
        self.step(LEFT_SIGN)
        for _ in range(LOST_START):
            last = self.step(NONE)
        self.assertIn('a', last['keys'])

    def test_gives_up_with_reason_when_route_never_returns(self):
        self.step(RIGHT_SIGN)
        for _ in range(LOST_LIMIT - 1):
            self.assertEqual(self.step(NONE)['page'], 'race')
        stop = self.step(NONE)
        self.assertEqual(stop['page'], 'stuck')
        self.assertIn('找不回路线', stop['label'])
        self.assertNotIn('keys', stop)

    def test_lost_without_any_confirmed_direction_never_guesses(self):
        for _ in range(LOST_START + 5):
            result = self.step(NONE)
            self.assertEqual(result['keys'][0], 'w')
            self.assertNotIn('a', result['keys'])
            self.assertNotIn('d', result['keys'])

    def test_stall_turns_then_flips_then_stops_with_reason(self):
        self.step(LEFT_SIGN)
        keys = [self.step(CENTERED, 'zero') for _ in range(STALL_LIMIT - 1)]
        self.assertFalse(any('a' in r['keys'] or 'd' in r['keys'] for r in keys[:STALL_START - 1]))
        self.assertIn('a', keys[STALL_START - 1]['keys'])
        self.assertIn('d', keys[STALL_FLIP - 1]['keys'])
        self.assertTrue(all('shift' not in r['keys'] for r in keys))
        stop = self.step(CENTERED, 'zero')
        self.assertEqual(stop['page'], 'stuck')
        self.assertIn('转向脱困后仍未起步', stop['label'])

    def test_stall_recovers_when_speed_returns(self):
        self.step(RIGHT_SIGN)
        for _ in range(STALL_START + 2):
            self.step(CENTERED, 'zero')
        moving = self.step(CENTERED)
        self.assertEqual(moving['page'], 'race')
        self.assertNotIn('脱困', moving['label'])
        self.assertEqual(self.player.stopped, 0)

    def test_stall_flip_is_latched_when_an_opposite_sign_appears(self):
        # 维护者在 PR #22 复现：换边后出现相反强路标，原来会回到已失败的一侧。左右镜像各测一次。
        for start, opposite, first, second in ((LEFT_SIGN, RIGHT_SIGN, 'a', 'd'),
                                               (RIGHT_SIGN, LEFT_SIGN, 'd', 'a')):
            with self.subTest(start=first):
                self.player = Player()
                self.step(start)
                frames = [self.step(CENTERED, 'zero') for _ in range(STALL_FLIP)]
                self.assertTrue(all(first in r['keys'] for r in frames[STALL_START - 1:STALL_FLIP - 1]))
                self.assertIn(second, frames[STALL_FLIP - 1]['keys'])
                later = [self.step(opposite, 'zero') for _ in range(STALL_LIMIT - STALL_FLIP - 1)]
                self.assertTrue(all(second in r['keys'] and first not in r['keys'] for r in later), later)
                stop = self.step(opposite, 'zero')
                self.assertEqual(stop['page'], 'stuck')
                self.assertNotIn('keys', stop)

    def test_after_stall_speed_returns_current_sign_steers_again(self):
        for start, current, key in ((LEFT_SIGN, RIGHT_SIGN, 'd'), (RIGHT_SIGN, LEFT_SIGN, 'a')):
            with self.subTest(current=key):
                self.player = Player()
                self.step(start)
                for _ in range(STALL_FLIP + 2):
                    self.step(CENTERED, 'zero')
                moving = self.step(current)
                self.assertEqual(moving['page'], 'race')
                self.assertIn(key, moving['keys'])
                self.assertNotIn('脱困', moving['label'])
                self.assertEqual(self.player.stall_dir, 0)

    def test_new_race_forgets_old_direction(self):
        self.step(RIGHT_SIGN)
        self.player.step(self.frame, None, lambda name, *a, **k: (1, 1) if name in (
            'ride_title', 'ride_stage', 'ride_select', 'ride_first', 'ride_confirm') else None)
        self.assertEqual(self.player.heading, 0)


if __name__ == '__main__':
    unittest.main()
