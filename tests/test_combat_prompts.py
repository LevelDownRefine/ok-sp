"""#76 中央化解/闪避提示识别。合成图与模板替身，不连接客户端，不代表实机闪避或格挡成功。

真实模板用例需要 ok-script 的 FeatureSet，未安装时跳过。录像回放见 tools/combat_replay.py --prompts。
"""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

try:
    import cv2
    import numpy as np
    from src.daily_flow.modules import combat
except ModuleNotFoundError as error:
    if error.name not in ('numpy', 'cv2'):
        raise
    combat = None

try:
    from ok.feature.FeatureSet import FeatureSet
except Exception:  # ok-script 未安装或其依赖缺失
    FeatureSet = None

ROOT = Path(__file__).resolve().parents[1]
KEY = (960, 705)  # 录像实测中央按键中心
TEXT = {'parry': (960, 737), 'dodge': (960, 735)}


def fake_hit(found, scaled=True, calls=None):
    """found: {(name, scale): 中心点}。scaled=False 模拟旅馆选门等只接受原尺寸的调用方。"""
    if scaled:
        def hit(name, x, y, r, b, threshold=.90, scale=1.0):
            if calls is not None:
                calls.append((name, scale))
            return found.get((name, scale))
        hit.scaled = True
    else:
        def hit(name, x, y, r, b, threshold=.90):
            if calls is not None:
                calls.append((name, 1.0))
            return found.get((name, 1.0))
    return hit


@unittest.skipIf(combat is None, '需要 NumPy 和 OpenCV')
class CenterPromptLogicTests(unittest.TestCase):
    def parts(self, kind):
        return combat.DODGE_PARTS if kind == 'dodge' else combat.PARRY_PARTS

    def read(self, kind, found, **kw):
        return getattr(combat, 'center_'+kind)(fake_hit(found, **kw))

    def test_key_and_word_must_both_appear_aligned(self):
        for kind in ('parry', 'dodge'):
            key, word = self.parts(kind)
            with self.subTest(kind=kind):
                self.assertTrue(self.read(kind, {(key, 1.0): KEY, (word, 1.0): TEXT[kind]}))
                self.assertFalse(self.read(kind, {(key, 1.0): KEY}))
                self.assertFalse(self.read(kind, {(word, 1.0): TEXT[kind]}))
                # 字样偏离中轴、贴住按键或跑到按键上方都不是同一个提示。
                for text in ((970, 735), (960, 720), (960, 690), (960, 750)):
                    self.assertFalse(self.read(kind, {(key, 1.0): KEY, (word, 1.0): text}), text)

    def test_fade_in_scale_needs_key_and_word_at_the_same_scale(self):
        key, word = combat.DODGE_PARTS
        self.assertTrue(self.read('dodge', {(key, .85): (960, 706), (word, .85): (960, 732)}))
        self.assertFalse(self.read('dodge', {(key, .85): (960, 706), (word, 1.0): (960, 735)}))
        # 只接受原尺寸的调用方不会收到 scale 参数，也就只认原尺寸提示。
        calls = []
        self.assertFalse(self.read('dodge', {(key, .85): (960, 706), (word, .85): (960, 732)},
                                   scaled=False, calls=calls))
        self.assertEqual({scale for _, scale in calls}, {1.0})

    def test_parry_keeps_combined_marker_fallback(self):
        self.assertTrue(self.read('parry', {(combat.PARRY_MARKS[1], 1.0): (960, 720)}))
        self.assertFalse(self.read('dodge', {(combat.PARRY_MARKS[1], 1.0): (960, 720)}))


@unittest.skipIf(combat is None, '需要 NumPy 和 OpenCV')
class PlayerPromptTests(unittest.TestCase):
    HUD = {'combat_clock': (930, 177), 'combat_objective': (160, 270), 'combat_e_key': (1768, 897)}

    def step(self, visible, **options):
        found = {(k, 1.0): v for k, v in self.HUD.items()}
        found.update({(name, 1.0): point for name, point in visible.items()})
        config = {combat.OPTIONAL[k]: v for k, v in options.items()}
        return combat.Player().step(np.zeros((1080, 1920, 3), np.uint8), SimpleNamespace(config=config),
                                    fake_hit(found))

    def test_dodge_is_opt_in_and_counts_as_combat_evidence(self):
        key, word = combat.DODGE_PARTS
        seen = {key: KEY, word: TEXT['dodge']}
        self.assertEqual(self.step(seen)['page'], 'unknown')
        result = self.step(seen, dodge=True)
        self.assertEqual((result['page'], result['dodge'], result['parry']), ('combat', True, False))
        self.assertFalse(self.step(seen, parry=True)['dodge'])

    def test_resident_shift_hint_alone_is_not_a_prompt(self):
        result = self.step({'combat_shift_key': (1823, 634)}, dodge=True, parry=True)
        self.assertEqual(result['page'], 'combat')
        self.assertFalse(result['dodge'] or result['parry'])

    def test_both_center_prompts_in_one_frame_are_a_conflict(self):
        seen = dict(zip(combat.DODGE_PARTS, (KEY, TEXT['dodge'])))
        seen.update(zip(combat.PARRY_PARTS, (KEY, TEXT['parry'])))
        self.assertEqual(self.step(seen, dodge=True, parry=True)['page'], 'unknown')


@unittest.skipIf(combat is None, '需要 NumPy 和 OpenCV')
class PromptRegionCompatTests(unittest.TestCase):
    def features(self, names):
        mark = SimpleNamespace(x=900, y=650, width=40, height=30)
        return SimpleNamespace(feature_exists=lambda n: n in names, feature_dict={n: mark for n in names})

    def test_packaged_dodge_parts_replace_local_prompt_requirement(self):
        option = {combat.OPTIONAL['dodge']: True}
        packaged = {'sp_auto_'+n for n in combat.DODGE_PARTS}
        self.assertEqual(combat.prompt_regions(self.features(packaged), option), {})
        with self.assertRaises(RuntimeError):
            combat.prompt_regions(self.features(set()), option)
        # 旧的本地预警模板仍然可用。
        local = combat.prompt_regions(self.features({'sp_auto_combat_dodge_prompt'}), option)
        self.assertEqual(local, {'dodge': (882, 632, 958, 698)})
        self.assertEqual(combat.prompt_regions(self.features(set()), {}), {})


@unittest.skipIf(combat is None, '需要 NumPy 和 OpenCV')
class PromptDecisionTests(unittest.TestCase):
    def setUp(self):
        self.config = {combat.OPTIONAL['parry']: True, combat.OPTIONAL['dodge']: True, combat.ATTACK: True}
        self.base = dict(page='combat', timed=True, layout=0, parry=False, dodge=False,
                         ultimate_ready=False, skill_ready=False)

    def actions(self, kinds, config=None):
        d = combat.Decision()
        out = []
        for i, kind in enumerate(kinds):
            state = dict(self.base, **({kind: True} if kind in ('parry', 'dodge') else {}))
            out.append(d.next_action(state, config or self.config, i*.033))
        return out

    def test_defence_waits_for_second_sighting_and_preempts_attack(self):
        # 第二次看到才派发；提示消失至少两帧且满 PROMPT_CLEAR 后才恢复普攻。
        self.assertEqual(self.actions(['', 'dodge', 'dodge', 'dodge', '', '', '', '', '']),
                         [None, None, 'dodge', None, None, None, None, 'attack', 'attack'])

    def test_alternating_prompts_never_fire(self):
        self.assertEqual([a for a in self.actions(['', 'parry', 'dodge'] * 4) if a in ('parry', 'dodge')], [])

    def test_disabled_dodge_keeps_attacking(self):
        config = dict(self.config, **{combat.OPTIONAL['dodge']: False})
        self.assertNotIn('dodge', self.actions(['', 'dodge', 'dodge', 'dodge'], config))


def _paste(frame, image, center, scale=1.0):
    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    h, w = image.shape[:2]
    x, y = round(center[0]-w/2), round(center[1]-h/2)
    frame[y:y+h, x:x+w] = image


@unittest.skipIf(combat is None or FeatureSet is None, '需要 ok-script 的 FeatureSet')
class PackagedTemplateTests(unittest.TestCase):
    """用随包模板合成提示，经 frame_hit → OK find_feature 的真实匹配路径。"""

    @classmethod
    def setUpClass(cls):
        cls.features = FeatureSet(False, str(ROOT/'assets/features.json'), 0, 0,
                                  template_folder=str(ROOT/'assets/templates'))
        cls.features.check_size(np.zeros((1080, 1920, 3), np.uint8))
        cls.mats = {}
        for name in (*combat.DODGE_PARTS, *combat.PARRY_PARTS, 'combat_shift_key'):
            assert cls.features.feature_exists('sp_auto_'+name), name
            cls.mats[name] = cls.features.feature_dict['sp_auto_'+name].mat

    def background(self, kind):
        rng = np.random.default_rng(76)
        frame = np.empty((1080, 1920, 3), np.uint8)
        frame[:] = {'blue': (150, 95, 70), 'red': (60, 50, 200)}[kind]
        noise = rng.integers(-12, 13, frame.shape)
        return np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    def read(self, frame):
        hit = combat.frame_hit(frame, self.features)
        return combat.center_parry(hit), combat.center_dodge(hit)

    def test_prompts_on_blue_and_red_backgrounds_at_full_and_fade_in_scale(self):
        for bg in ('blue', 'red'):
            for scale in (1.0, .85):
                for kind, parts in (('dodge', combat.DODGE_PARTS), ('parry', combat.PARRY_PARTS)):
                    with self.subTest(bg=bg, scale=scale, kind=kind):
                        frame = self.background(bg)
                        _paste(frame, self.mats[parts[0]], (KEY[0], KEY[1]+round(1-scale)), scale)
                        dy = (TEXT[kind][1]-KEY[1])*scale
                        _paste(frame, self.mats[parts[1]], (TEXT[kind][0], round(KEY[1]+dy)), scale)
                        self.assertEqual(self.read(frame), (kind == 'parry', kind == 'dodge'))

    def test_lone_parts_effects_and_resident_hint_do_not_trigger(self):
        cases = {}
        frame = self.background('red')
        _paste(frame, self.mats['combat_dodge_key'], KEY)
        cases['shift_key_only'] = frame
        frame = self.background('blue')
        _paste(frame, self.mats['combat_dodge_text'], TEXT['dodge'])
        cases['word_only'] = frame
        frame = self.background('blue')
        _paste(frame, self.mats['combat_shift_key'], KEY)
        _paste(frame, self.mats['combat_dodge_text'], TEXT['dodge'])
        cases['resident_shift_moved_to_center'] = frame
        frame = self.background('red')
        cv2.ellipse(frame, (900, 720), (90, 140), 0, -60, 60, (255, 255, 255), 9)  # 白色弧光
        cv2.circle(frame, (962, 704), 11, (250, 250, 250), 2)  # 锁定点
        cv2.circle(frame, (962, 704), 3, (255, 255, 255), -1)
        cases['arc_and_lock_point'] = frame
        frame = self.background('red')
        frame[650:780, 880:1040] = (30, 140, 250)  # 火光色块
        frame[700:720, 930:990] = (200, 230, 255)
        cases['flame_patch'] = frame
        for name, frame in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.read(frame), (False, False))

    def test_hud_side_shift_hint_is_outside_the_center_search(self):
        frame = self.background('blue')
        _paste(frame, self.mats['combat_shift_key'], (1827, 634))
        _paste(frame, self.mats['combat_dodge_text'], (1827, 664))
        self.assertEqual(self.read(frame), (False, False))


@unittest.skipIf(combat is None, '需要 NumPy 和 OpenCV')
class ReplaySummaryTests(unittest.TestCase):
    def test_summary_counts_per_type(self):
        from tools.combat_replay import summarise
        rows = []
        for frame in range(40):
            raw_p = 5 <= frame <= 8
            raw_d = 20 <= frame <= 22 or frame == 35
            rows.append(dict(frame=str(frame), raw_parry=str(int(raw_p)), raw_dodge=str(int(raw_d)),
                             parry=str(int(raw_p)), dodge=str(int(raw_d and frame != 20)),
                             action={6: 'parry', 21: 'dodge', 22: 'dodge', 35: 'dodge'}.get(frame, '')))
        labels = [('parry', 4, 9), ('dodge', 20, 23), ('parry', 30, 31)]
        result = summarise(rows, labels, fps=10)
        self.assertEqual(result['parry']['segments'], 2)
        self.assertEqual(result['parry']['missed'], [(30, 31)])
        self.assertEqual(result['parry']['first_action_s'], [.2, .2, .2])
        self.assertEqual(result['dodge']['repeated'], [(20, 23)])
        self.assertEqual(result['dodge']['false_actions'], [35])
        self.assertEqual(result['dodge']['raw_false_frames'], [35])
        self.assertEqual(result['dodge']['page_first_s'], [.1, .1, .1])
        self.assertEqual(result['dodge']['intended'], 3)

    def test_labels_file_is_consistent(self):
        from tools.combat_replay import read_labels
        labels = read_labels(ROOT/'tests/combat_prompt_labels.csv')
        self.assertEqual(sum(k == 'parry' for k, *_ in labels), 23)
        self.assertEqual([(a, b) for k, a, b in labels if k == 'dodge'], [(1166, 1175), (2309, 2350)])
        spans = sorted((a, b) for _, a, b in labels)
        self.assertTrue(all(b1 < a2 for (_, b1), (a2, _) in zip(spans, spans[1:])))
        self.assertTrue(all(b < 2804 for _, b in spans))


VIDEO = os.environ.get('OK_SP_COMBAT_VIDEO')


@unittest.skipUnless(VIDEO and combat is not None and FeatureSet is not None
                     and callable(getattr(cv2, 'VideoCapture', None)),
                     '设置 OK_SP_COMBAT_VIDEO 为 v0.0.33-beta.1 附件 combat-shift-parry.mp4 的本地路径后运行')
class RecordedPromptReplayTests(unittest.TestCase):
    """逐帧回放 #76 录像（约 1 分钟）。只核对识别与拟派发动作，不代表实机格挡或闪避成功。"""

    def test_recorded_prompts(self):
        from tools.combat_replay import load_features, prompt_replay, read_labels, summarise
        config = {combat.OPTIONAL['parry']: True, combat.OPTIONAL['dodge']: True, combat.ATTACK: True,
                  '大招 Q': False, '技能 E': False}
        capture = cv2.VideoCapture(VIDEO)
        try:
            rows = list(prompt_replay(capture, (0, 0, 1920, 1080), 1, load_features(ROOT), config))
        finally:
            capture.release()
        result = summarise(rows, read_labels(ROOT/'tests/combat_prompt_labels.csv'))
        for kind in ('parry', 'dodge'):
            with self.subTest(kind=kind):
                out = result[kind]
                self.assertEqual((out['raw_false_frames'], out['false_frames'], out['false_actions'],
                                  out['repeated'], out['errors']), ([], [], [], [], 0))
                self.assertEqual(out['raw_detected'], out['segments'])
        self.assertGreaterEqual(result['parry']['answered'], 21)
        self.assertLessEqual(result['parry']['first_action_s'][1], .15)
        # 取样段 2309–2350 须派发；独立验证段 1166–1175 识别到提示，但画面泛红时目标行未确认，按规则不派发。
        self.assertNotIn((2309, 2350), result['dodge']['missed'])


if __name__ == '__main__':
    unittest.main()
