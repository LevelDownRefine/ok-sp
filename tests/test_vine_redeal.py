"""#78 红藤弃牌后新手牌已发齐：8/8 边缘漏读的交叉核对与有界第二帧确认。

仅合成测试：画面用项目清单内的牌角拼合（tests.test_vine_recog._frame），牌桌标志与按钮数字
用 OK FeatureSet 替身按给定分数和阈值返回，分数取维护者离线测得的量级（size≈.819、
d3≈.81、p4≈.93）。时钟、窗口与截图均为替身，FrameGate 与 run_activity 为真实实现。
"""
from collections import defaultdict
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.actions import acquire_window_lease
from src.daily_flow.activities import run_activity
from src.daily_flow.modules import vine
from src.daily_flow.modules.vine_recog import card_center_x
from src.daily_flow.modules.vine_rules import RANKS
from tests.test_vine_recog import _frame

SIZE_BOX = (897, 979, 1031, 1048)
SCORE_BOX = (1496, 137, 1896, 181)
H0 = ('aR', 'kG', 'qB', 'jY', 'tR', '9B', '8G', '7Y')
DISCARD = (0, 1, 2)
H1 = ('jY', 'tR', '9B', '8G', '7Y', '6R', '5B', '4G')
H2 = ('jY', 'tR', '9B', '8G', '7Y', '6R', '5B', '3G')
NINE = ('aR', 'kG', 'qB', 'jY', 'tR', '9B', '8G', '7Y', '6R')
TABLE = {'order': .9, 'discard': .9}
# 弃牌前：已抬起 3 张，8/8、弃牌 4、出牌 4 都清晰。
BEFORE = dict(TABLE, size=.9, play=.9, a4=.93, d4=.9)
# 弃牌后新手牌：8/8 模板边缘漏读、弃牌 3 需第二档复核、出牌 4 清晰。
AFTER = dict(TABLE, size=.819, play_off=.9, p4=.93, d3=.81)
AFTER_NO_D = {k: v for k, v in AFTER.items() if k != 'd3'}


class Scene:
    def __init__(self, cards=(), selected=(), marks=None, text=None):
        self.cards, self.selected = tuple(cards), tuple(selected)
        self.marks = dict(marks or {})
        self.text = dict(text or {})
        self.base = _frame(self.cards, self.selected) if self.cards else np.zeros((1080, 1920, 3), np.uint8)

    def score(self, key, box):
        if len(key) == 2 and key[0] in 'rs' and key[1] in RANKS:
            n = len(self.cards)
            for i, card in enumerate(self.cards):
                slot = 546+110*i if n == 8 else 534+98*i
                if box[0]+33 == slot and key == ('s' if i in self.selected else 'r')+card[0]:
                    return .9
            return None
        return self.marks.get(key)


BLANK = Scene()


class Features:
    """OK FeatureSet 替身，只实现 unique_hit 用到的接口；按阈值返回区域内单个命中。"""

    def __init__(self, scene_of):
        self.scene_of = scene_of
        mat = np.tile((np.arange(8, dtype=np.uint8)*30)[None, :, None], (8, 1, 3))
        self.feature_dict = defaultdict(lambda: NS(mat=mat))

    def check_size(self, frame):
        return True

    def feature_exists(self, name):
        return True

    def find_feature(self, frame, name, threshold=0, x=0, y=0, to_x=1, to_y=1, limit=2, **kw):
        box = (round(x*1920), round(y*1080), round(to_x*1920), round(to_y*1080))
        score = self.scene_of(frame).score(name.removeprefix('sp_auto_vine_'), box)
        if score is None or score < threshold:
            return []
        cx, cy = (box[0]+box[2])//2, (box[1]+box[3])//2
        return [NS(x=cx-2, y=cy-2, width=4, height=4)]


def text_of(scene_of):
    def text(frame, task, box):
        scene = scene_of(frame)
        if box[:2] == SCORE_BOX[:2]:
            return scene.text.get('score', '我方1200对方8000' if scene.cards else '')
        if box == SIZE_BOX:
            return scene.text.get('size', '')
        return ''
    return text


def fixed_choice(*args):
    return ('discard', DISCARD, '弃牌', 0)


class Harness:
    """run_activity 真实循环 + 真实 vine.Player。弃牌后按相对时间给出画面。"""

    def __init__(self, test, after, *, timeout=120, same_object=False):
        self.test, self.after = test, after
        self.clock = NS(now=0.)
        self.submitted_at = None
        self.inputs = []
        self.frames = {}
        self.same_object = same_object
        self.window = NS(hwnd=5)
        self.executor = NS(method=NS(hwnd_window=self.window), _last_frame_time=0,
                           feature_set=Features(self.scene_of))
        self.native = NS(hwnd_window=self.window, target=5, size=(1920, 1080), check=Mock(),
                         click_client=Mock(side_effect=self.click))
        self.task = NS(executor=self.executor, next_frame=self.capture, info_set=Mock(),
                       sleep=Mock(side_effect=self.sleep), vine_retry={},
                       config={'总超时（秒）': timeout, '末关额外次数': 0, '当前关为末关': False,
                               '通关后进入下一关': False})
        self.player = None
        self.last = None

    def sleep(self, seconds):
        self.clock.now += seconds

    def scene_of(self, frame):
        return self.frames[id(frame)][1]

    def current(self):
        if self.submitted_at is None:
            return Scene(H0, DISCARD, BEFORE)
        if len(self.inputs) > 1:
            return Scene(marks={'notice': .95})
        return self.after(self.clock.now - self.submitted_at)

    def capture(self):
        self.executor._last_frame_time += 1
        if self.same_object and self.last is not None and self.submitted_at is not None:
            return self.last
        scene = self.current()
        frame = scene.base.copy()
        self.frames = {k: v for k, v in list(self.frames.items())[-3:]}
        self.frames[id(frame)] = (frame, scene)
        self.last = frame
        return frame

    def click(self, key, point, guard):
        guard()
        self.inputs.append((key, point))
        if self.submitted_at is None:
            self.submitted_at = self.clock.now

    def make_player(self):
        self.player = vine.Player()
        self.player.strategy.decide = fixed_choice
        return self.player

    def run(self):
        with patch('src.daily_flow.activities.monotonic', side_effect=lambda: self.clock.now), \
                patch.object(vine, '_text', side_effect=text_of(self.scene_of)), \
                acquire_window_lease() as lease:
            return run_activity(self.task, self.native, lease, NS(assert_clear=Mock()), 'vine',
                                self.make_player, ())

    def statuses(self):
        return [c.args[1] for c in self.task.info_set.call_args_list if c.args[0] == '牌局状态']


DISCARD_CLICK = ('activity_hand', (601, 692))
SELECT_FIRST = ('activity_hand', (card_center_x(8, 0), 965))


def timeline(arrive, scene):
    return lambda t: scene if t >= arrive else BLANK


class RedealLoopTests(unittest.TestCase):
    def test_late_first_full_read_confirms_on_independent_frame_without_rediscard(self):
        # 新手牌 17.65 秒出现，前两次读数弃牌数字未读出；首份有效读数已过 18 秒，由第二帧确认继续。
        # 读数不全由画面给出，不依赖数字阈值档位（与 #37 的阈值调整无关）。
        times = []

        def after(t):
            if t < 17.65:
                return BLANK
            times.append(t)
            return Scene(H1, (), AFTER_NO_D if len(times) <= 2 else dict(AFTER, d3=.9))
        h = Harness(self, after)
        result = h.run()
        self.assertIn('确认提示', result)
        self.assertEqual(h.inputs, [DISCARD_CLICK, SELECT_FIRST])
        # 两次不全、首份有效读数、独立第二帧确认、点选前的稳定复读，共 5 帧。
        self.assertEqual(len(times), 5)
        self.assertGreater(times[2], 18)
        self.assertLess(times[3], times[2] + 2)
        statuses = '；'.join(h.statuses())
        self.assertIn('剩余次数未确认', statuses)
        self.assertIn('等待第二帧确认', statuses)
        for secret in ('我方', '1200', 'jY', '8/8'):
            self.assertNotIn(secret, statuses)

    def test_measured_scores_continue_within_original_wait(self):
        # 维护者离线量级：size≈.819、d3≈.81、p4≈.93，新手牌接近 18 秒才出现。
        times = []

        def after(t):
            if t < 17.65:
                return BLANK
            times.append(t)
            return Scene(H1, (), AFTER)
        h = Harness(self, after)
        result = h.run()
        self.assertIn('确认提示', result)
        self.assertEqual(h.inputs, [DISCARD_CLICK, SELECT_FIRST])
        # 弃牌数字在原 18 秒等待内逐档复核，第二帧紧随其后，不再追加整轮重识别。
        self.assertLess(times[-1], 18.6)

    def test_old_hand_unchanged_counter_or_flash_never_authorizes_next_input(self):
        cases = {
            'old_cards': Scene(H0, (), dict(AFTER, d3=.9)),
            'counter_not_spent': Scene(H1, (), dict(TABLE, size=.9, play_off=.9, p4=.93, d4=.9)),
            'button_conflict': Scene(H1, (), dict(AFTER, d3=.9, d2=.9)),
        }
        for name, scene in cases.items():
            with self.subTest(name):
                h = Harness(self, timeline(17.65, scene))
                result = h.run()
                self.assertEqual(h.inputs, [DISCARD_CLICK])
                self.assertIn('停止', result)
                self.assertLess(h.clock.now - h.submitted_at, 25)
        with self.subTest('flash'):
            h = Harness(self, lambda t: Scene(H1, (), dict(AFTER, d3=.9)) if 17.6 <= t < 17.8 else BLANK)
            result = h.run()
            self.assertEqual(h.inputs, [DISCARD_CLICK])
            self.assertIn('画面未恢复', result)
            self.assertIn('过场', result)

    def test_alternating_reads_time_out_as_waiting_for_second_frame(self):
        one, two = Scene(H1, (), dict(AFTER, d3=.9)), Scene(H2, (), dict(AFTER, d3=.9))

        def after(t):
            if t < 17.5:
                return BLANK
            return one if round((t-17.5)/.2) % 2 == 0 else two
        h = Harness(self, after)
        result = h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])
        self.assertIn('等待第二帧确认超时', result)
        self.assertLess(h.clock.now - h.submitted_at, 20)

    def test_count_phase_timeout_is_reported(self):
        h = Harness(self, timeline(3, Scene(H1, (), dict(AFTER, size=.7))))
        result = h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])
        self.assertIn('手牌数量未确认', result)
        self.assertIn('复核 0 次', result)

    def test_counter_phase_timeout_keeps_reason_and_review_count(self):
        h = Harness(self, timeline(3, Scene(H1, (), dict(AFTER, d3=.7))))
        result = h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])
        self.assertIn('出牌或弃牌剩余次数未读全', result)
        self.assertIn('剩余次数未确认', result)
        self.assertIn('已重新识别 3 次', result)
        self.assertIn('等待中复核 3 次', result)

    def test_same_cached_frame_stops_reading(self):
        h = Harness(self, timeline(0, Scene(H1, (), AFTER)), same_object=True)
        with self.assertRaisesRegex(RuntimeError, '重复画面'):
            h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])

    def test_total_timeout_takeover_and_focus_loss_still_apply_while_confirming(self):
        one, two = Scene(H1, (), dict(AFTER, d3=.9)), Scene(H2, (), dict(AFTER, d3=.9))

        def after(t):
            if t < 17.5:
                return BLANK
            return one if round((t-17.5)/.2) % 2 == 0 else two
        h = Harness(self, after, timeout=19)
        with self.assertRaisesRegex(RuntimeError, '总超时'):
            h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])

        h = Harness(self, after)
        def takeover():
            if h.submitted_at is not None and h.clock.now - h.submitted_at > 18.2:
                raise RuntimeError('用户接管')
        h.task.check_runtime = takeover
        with self.assertRaisesRegex(RuntimeError, '用户接管'):
            h.run()
        self.assertEqual(h.inputs, [DISCARD_CLICK])

        from src.daily_flow.window_retry import WindowTemporarilyBlocked
        h = Harness(self, after)
        def blocked():
            if h.submitted_at is not None and h.clock.now - h.submitted_at > 18.2:
                raise WindowTemporarilyBlocked('窗口失焦')
        h.native.check = Mock(side_effect=blocked)
        result = h.run()
        self.assertIn('失焦', result)
        self.assertEqual(h.inputs, [DISCARD_CLICK])


class SizeCrossCheckTests(unittest.TestCase):
    def step(self, scene, player=None, frame=None):
        frame = scene.base.copy() if frame is None else frame
        player = player or vine.Player()
        player.strategy.decide = fixed_choice
        hit_features = Features(lambda f: scene)

        def hit(name, x, y, r, b, threshold=.90):
            found = hit_features.find_feature(frame, 'sp_auto_'+name, threshold, x/1920, y/1080, r/1920, b/1080)
            return (found[0].x+2, found[0].y+2) if found else None
        with patch.object(vine, '_text', side_effect=text_of(lambda f: scene)):
            return player.step(frame, None, hit)

    def test_eight_of_eight_edge_miss_is_cross_checked(self):
        state = self.step(Scene(H1, (), AFTER | {'d3': .9}))
        self.assertEqual((state['page'], state.get('hand_size'), state.get('cards')), ('hand', 8, H1))
        self.assertEqual(state.get('click'), SELECT_FIRST[1])
        self.assertEqual(self.step(Scene(H1, (), AFTER | {'d3': .9}, {'size': '8/8'}))['page'], 'hand')

    def test_edge_read_rejects_residual_blurred_or_conflicting_count(self):
        base = AFTER | {'d3': .9}
        rejected = {
            'blurred': Scene(H1, (), base | {'size': .75}),
            'no_order': Scene(H1, (), {k: v for k, v in base.items() if k != 'order'}),
            'rule_overlay': Scene(H1, (), base | {'rule': .95}),
            'ocr_other_count': Scene(H1, (), base, {'size': '7/8'}),
            'ocr_nine': Scene(H1, (), base, {'size': '9/9'}),
            'nine_cards': Scene(NINE, (), base),
        }
        residual = Scene(H1, (), base)
        residual.base[800:1000, 546+110*7-20:546+110*7+90] = 0
        rejected['residual'] = residual
        for name, scene in rejected.items():
            with self.subTest(name):
                self.assertNotIn('click', self.step(scene))
        with self.subTest('nine_layout_also_reads'):
            real = vine.read_hand
            def both(frame, hit, count=8):
                return real(frame, hit, 8) if count == 9 else real(frame, hit, count)
            with patch.object(vine, 'read_hand', side_effect=both):
                self.assertNotIn('click', self.step(Scene(H1, (), base)))

    def test_nine_and_eleven_ocr_fallback_kept(self):
        state = self.step(Scene(NINE, (), dict(TABLE, size=.5, play_off=.9, p4=.93, d3=.9), {'size': '9/9'}))
        self.assertEqual((state['page'], state['hand_size']), ('hand', 9))
        eleven = tuple('aR kG qB jY tR 9B 8G 7Y 6R 5B 4G'.split())
        with patch.object(vine, 'read_hand', return_value=(eleven, ())) as read:
            state = self.step(Scene(H1, (), dict(TABLE, size=.5, play_off=.9, p4=.93, d3=.9), {'size': '11/11'}))
        self.assertEqual(state['hand_size'], 11)
        self.assertEqual(read.call_args.args[2], 11)

    def submitted(self):
        player = vine.Player()
        before = self.step(Scene(H0, DISCARD, BEFORE), player)
        self.assertEqual(before['click'], DISCARD_CLICK[1])
        player.after_click(before)
        return player

    def test_second_read_must_come_from_another_capture(self):
        # 8/8 清晰，只核对「同一次捕获不能作第二份读数」。
        scene = Scene(H1, (), AFTER | {'d3': .9, 'size': .9})
        player = self.submitted()
        frame = scene.base.copy()
        self.assertEqual(self.step(scene, player, frame), {'page': 'transition'})
        self.assertEqual(self.step(scene, player, frame), {'page': 'transition'})
        self.assertEqual(self.step(scene, player, frame[:]), {'page': 'transition'})
        self.assertEqual(getattr(player, 'wait_phase', None), 'second_frame')
        state = self.step(scene, player, frame.copy())
        self.assertEqual((state['page'], state['discards'], state['plays']), ('hand', 3, 4))
        self.assertIsNone(getattr(player, 'wait_phase', None))

    def test_wait_phases_after_submit(self):
        player = self.submitted()
        self.step(BLANK, player)
        self.assertEqual(getattr(player, 'wait_phase', None), 'transition')
        self.step(Scene(H1, (), AFTER | {'size': .7}), player)
        self.assertEqual(getattr(player, 'wait_phase', None), 'count')
        self.assertEqual(self.step(Scene(H1, (), AFTER_NO_D), player).get('reason'), '出牌或弃牌剩余次数未读全')
        self.step(Scene(H0, (), AFTER | {'d3': .9}), player)
        self.assertEqual(getattr(player, 'wait_phase', None), 'transition')
        # 分数在弃牌后变化也不是新手牌。
        self.step(Scene(H1, (), AFTER | {'d3': .9}, {'score': '我方1300对方8000'}), player)
        self.assertEqual(getattr(player, 'wait_phase', None), 'transition')


if __name__ == '__main__':
    unittest.main()
