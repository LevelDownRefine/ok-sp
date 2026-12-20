"""骑术赛道选择：按 ID 选取、传送前与开赛前核对、缺证据时停止。不向游戏发送输入。"""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.daily_flow.modules import riding_tracks
from src.daily_flow.modules.riding_tracks import DEFAULT, EVIDENCE, OPTION, OPTIONS, REWARD, TRACKS

try:
    import numpy as np
    from src.daily_flow.modules.riding import Player, _menu
    from src.daily_flow.modules.riding_nav import step as nav_step
except ModuleNotFoundError as error:
    if error.name not in ('cv2', 'numpy'):
        raise
    np = None

ALL = lambda key: True  # noqa: E731
HUD = ('laps', 'time', 'hoof', 'shift')


def complete(track, race_ready=False):
    """测试用：假定维护者已补齐该赛道的模板和位置（与 07 同位置）。"""
    base = EVIDENCE[7]
    ev = EVIDENCE[track.id]
    return replace(ev, nav_row_box=base.nav_row_box, floating_box=base.floating_box,
                   stage_box=base.stage_box, extra=tuple((k, (0, 0, 1920, 1080)) for k, _ in ev.extra),
                   race_ready=race_ready)


def task(name=None, **config):
    if name is not None:
        config[OPTION] = name
    return SimpleNamespace(config=config)


class TrackTableTests(unittest.TestCase):
    def test_four_reward_tracks_by_id(self):
        self.assertEqual([(t.code, t.gameplay_id, t.laps) for t in REWARD],
                         [('06', 11231901, 2), ('07', 11411901, 2), ('08', 11251901, 2), ('10', 11141901, 2)])
        self.assertEqual(list(OPTIONS.values()), [6, 7, 8, 10])
        self.assertIs(DEFAULT, TRACKS[7])
        self.assertEqual(DEFAULT.name, '白日大道教堂北区')

    def test_same_name_non_reward_entries_never_selected(self):
        for fake, real in ((9, 6), (2, 10)):
            self.assertEqual(TRACKS[fake].name, TRACKS[real].name)
            self.assertFalse(TRACKS[fake].reward)
            track, reason = riding_tracks.selected({OPTION: TRACKS[fake].name})
            self.assertIs(track, TRACKS[real])
            self.assertIsNone(reason)
            self.assertNotIn(fake, OPTIONS.values())
            self.assertNotIn(fake, EVIDENCE)
        # 06 与 09 共用 GameplayID，身份只能按赛道 ID。
        self.assertEqual(TRACKS[9].gameplay_id, TRACKS[6].gameplay_id)
        self.assertNotEqual(TRACKS[2].laps, 2)

    def test_default_and_invalid_setting(self):
        for config in (None, {}, {OPTION: ''}, {OPTION: None}):
            self.assertEqual(riding_tracks.selected(config), (DEFAULT, None))
        self.assertIs(riding_tracks.of(None), DEFAULT)
        for bad in ('白日大道教堂南区', '莫戈街桥前区赛道', 9, 7):
            track, reason = riding_tracks.selected({OPTION: bad})
            self.assertIsNone(track)
            self.assertIn('不是可选的奖励赛道', reason)
            self.assertIsNone(riding_tracks.of(task(bad)))

    def test_readiness_default_unchanged(self):
        self.assertEqual(riding_tracks.readiness({}, ALL), (DEFAULT, None))
        # 07 可从赛前页启动：缺导航模板时仍由原导航流程处理，不提前停止。
        no_nav = lambda key: not key.startswith('ride_nav_')  # noqa: E731
        self.assertEqual(riding_tracks.readiness({}, no_nav), (DEFAULT, None))
        track, reason = riding_tracks.readiness({}, lambda key: key != 'ride_map')
        self.assertIn('ride_map', reason)

    def test_readiness_names_missing_templates_for_each_pending_track(self):
        for track in REWARD:
            if track is DEFAULT:
                continue
            found, reason = riding_tracks.readiness({OPTION: track.name}, ALL)
            self.assertIs(found, track)
            self.assertIn(f'缺少赛道 {track.code}', reason)
            self.assertIn('活动地点列表位置', reason)
            found, reason = riding_tracks.readiness({OPTION: track.name}, lambda key: False)
            self.assertIn(f'ride_map_{track.code}', reason)
            self.assertIn(f'ride_chosen_{track.code}', reason)
            # 负对照：补齐后不再报缺。
            with patch.dict(EVIDENCE, {track.id: complete(track)}):
                self.assertEqual(riding_tracks.readiness({OPTION: track.name}, ALL), (track, None))
        self.assertIn('ride_reward_06', riding_tracks.readiness({OPTION: '四冠街金融区'}, ALL)[1])
        # 06 的详情标题沿用已授权的 ride_nav_first。
        self.assertNotIn('ride_nav_title_06', riding_tracks.missing(TRACKS[6], lambda k: k == 'ride_nav_first'))


@unittest.skipIf(np is None, '需要 OK 便携包视觉库')
class SetupPageTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.frame[927:976, 1575:1647] = 220

    def menu(self, track, *seen):
        def find(name, *args):
            return (1500, 950) if name in seen else None
        return _menu(self.frame, find, track)

    def test_default_pages_unchanged(self):
        pages = (('stage', 'select', 'first', 'confirm'), ('map', 'second', 'confirm'),
                 ('chosen', 'final', 'ready'))
        labels = ['确认白日大道教堂北区', '确认赛道详情', '使用当前骑手和坐骑']
        for seen, label in zip(pages, labels):
            self.assertEqual(self.menu(DEFAULT, *seen), {'page': 'setup', 'click': (1500, 950), 'label': label})
            self.assertEqual(self.menu(DEFAULT, *seen), _menu(self.frame, lambda n, *a: (1500, 950) if n in seen
                                                              else None))
        self.assertEqual(self.menu(DEFAULT, 'stage', 'first', 'confirm'), {'page': 'unknown'})

    def test_each_track_selects_only_itself(self):
        patched = {t.id: complete(t) for t in REWARD if t is not DEFAULT}
        with patch.dict(EVIDENCE, patched):
            for track in REWARD:
                code = '' if track is DEFAULT else '_' + track.code
                extra = ('reward_06',) if track.code == '06' else ()
                view = self.menu(track, 'stage'+code, 'select', 'first', 'confirm', *extra)
                self.assertEqual(view['label'], '确认' + track.name)
                self.assertEqual(self.menu(track, 'map'+code, 'second', 'confirm')['page'], 'setup')
                for other in REWARD:
                    if other is track:
                        continue
                    ocode = '' if other is DEFAULT else '_' + other.code
                    for page in ('stage', 'map', 'chosen'):
                        wrong = self.menu(track, page+ocode, 'select', 'first', 'second', 'final',
                                          'confirm', 'ready')
                        self.assertEqual(wrong['page'], 'stuck', (track.code, other.code, page))
                        self.assertNotIn('click', wrong)
                        self.assertIn(other.title, wrong['label'])

    def test_wrong_track_on_real_evidence(self):
        # 只用现有模板：选 06 时出现 07 的赛前页，开赛前停止。
        for page in ('map', 'chosen'):
            view = self.menu(TRACKS[6], page, 'second', 'final', 'confirm', 'ready')
            self.assertEqual(view['page'], 'stuck')
            self.assertIn('与所选四冠街金融区赛道不符', view['label'])

    def test_missing_evidence_never_clicks(self):
        for track in REWARD:
            if track is DEFAULT:
                continue
            seen = [f'{k}_{track.code}' for k in ('stage', 'reward')] + ['select', 'first', 'confirm']
            self.assertEqual(self.menu(track, *seen), {'page': 'unknown'})
        # 06 与 09 同名：缺少区分证据时不确认第 1 页。
        with patch.dict(EVIDENCE, {6: complete(TRACKS[6])}):
            self.assertEqual(self.menu(TRACKS[6], 'stage_06', 'select', 'first', 'confirm')['page'], 'unknown')
            self.assertEqual(self.menu(TRACKS[6], 'stage_06', 'select', 'first', 'confirm',
                                       'reward_06')['page'], 'setup')

    def test_locked_track_stops_with_reason(self):
        for track in REWARD:
            if track is DEFAULT:
                continue
            with patch.dict(EVIDENCE, {track.id: complete(track)}):
                code = '_' + track.code
                view = self.menu(track, 'locked'+code, 'stage'+code, 'select', 'first', 'confirm', 'reward_06')
                self.assertEqual(view['page'], 'stuck')
                self.assertIn('未解锁', view['label'])
                self.assertNotIn('click', view)
                self.assertEqual(self.menu(track, 'stage'+code, 'select', 'first', 'confirm',
                                           'reward_06')['page'], 'setup')

    def test_unverified_race_stops_before_start(self):
        with patch.dict(EVIDENCE, {8: complete(TRACKS[8])}):
            view = self.menu(TRACKS[8], 'chosen_08', 'final', 'ready')
            self.assertEqual(view['page'], 'stuck')
            self.assertNotIn('click', view)
        with patch.dict(EVIDENCE, {8: complete(TRACKS[8], race_ready=True)}):
            self.assertEqual(self.menu(TRACKS[8], 'chosen_08', 'final', 'ready')['page'], 'setup')

    def test_invalid_setting_stops(self):
        self.assertEqual(self.menu(None, 'stage', 'select', 'first', 'confirm')['page'], 'stuck')


@unittest.skipIf(np is None, '需要 OK 便携包视觉库')
class PlayerTrackTests(unittest.TestCase):
    def step(self, player, config_task, *seen):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[927:976, 1575:1647] = 220

        def hit(name, x, y, r, b, threshold=.90):
            return ((x+r)//2, (y+b)//2) if name[5:] in seen else None
        return player.step(frame, config_task, hit)

    def test_race_only_for_verified_track(self):
        self.assertIn('keys', self.step(Player(), task('白日大道教堂北区'), *HUD))
        self.assertIn('keys', self.step(Player(), task(), *HUD))
        for name in ('四冠街金融区', '四冠街公司分部', '莫戈街桥前区', '不存在'):
            view = self.step(Player(), task(name), *HUD)
            self.assertEqual(view['page'], 'stuck')
            self.assertNotIn('keys', view)

    def test_player_uses_setting(self):
        seen = ('title', 'map', 'second', 'confirm')
        self.assertEqual(self.step(Player(), task(), *seen)['page'], 'setup')
        view = self.step(Player(), task('四冠街公司分部'), *seen)
        self.assertEqual(view['page'], 'stuck')
        self.assertIn('白日大道教堂北区赛道', view['label'])


@unittest.skipIf(np is None, '需要 OK 便携包视觉库')
class NavigationTrackTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.frame[315:346, 123:355] = 215
        self.frame[305:315, 67:341] = 195
        self.frame[970:1008, 1560:1675] = 215
        self.hits = {'ride_nav_places': (151, 157), 'ride_nav_travel': (1617, 989)}

    def nav(self, config_task):
        return nav_step(self.frame, config_task, lambda name, *a, **k: self.hits.get(name))

    def test_default_route_unchanged(self):
        self.hits.update({'ride_nav_target': (239, 330), 'ride_nav_first': (1539, 62)})
        self.assertEqual(self.nav(task()), ('course', (239, 330)))
        self.hits['ride_nav_chosen'] = (1572, 62)
        self.assertIsNone(self.nav(task()))
        del self.hits['ride_nav_first']
        self.hits['ride_nav_district'] = (1480, 134)
        self.assertEqual(self.nav(task()), ('travel', (1617, 989)))
        self.assertEqual(self.nav(None), ('travel', (1617, 989)))

    def test_other_track_needs_its_own_row_title_and_district(self):
        target = TRACKS[8]
        # 默认 07 的证据齐全，但选的是 08：不能传送到 07。
        self.hits.update({'ride_nav_target': (239, 330), 'ride_nav_chosen': (1572, 62),
                          'ride_nav_district': (1480, 134)})
        self.assertIsNone(self.nav(task(target.name)))
        with patch.dict(EVIDENCE, {8: complete(target)}):
            self.assertIsNone(self.nav(task(target.name)))
            self.hits['ride_nav_target_08'] = (239, 330)
            self.assertEqual(self.nav(task(target.name)), ('course', (239, 330)))
            self.hits['ride_nav_title_08'] = (1560, 62)
            self.assertIsNone(self.nav(task(target.name)))  # 两个标题冲突
            del self.hits['ride_nav_chosen']
            self.assertIsNone(self.nav(task(target.name)))  # 缺 08 的地区
            self.hits['ride_nav_district_08'] = (1480, 134)
            self.assertEqual(self.nav(task(target.name)), ('travel', (1617, 989)))

    def test_06_detail_title_uses_existing_template(self):
        self.hits.update({'ride_nav_first': (1539, 62), 'ride_nav_target_06': (239, 330),
                          'ride_nav_district_06': (1480, 134)})
        self.assertIsNone(self.nav(task('四冠街金融区')))  # 列表位置未知
        with patch.dict(EVIDENCE, {6: complete(TRACKS[6])}):
            self.assertEqual(self.nav(task('四冠街金融区')), ('travel', (1617, 989)))
            self.hits['ride_nav_chosen'] = (1572, 62)
            self.assertIsNone(self.nav(task('四冠街金融区')))

    def test_locked_stops_before_teleport(self):
        self.hits.update({'ride_nav_target_10': (239, 330), 'ride_locked_10': (900, 500)})
        with patch.dict(EVIDENCE, {10: complete(TRACKS[10])}):
            with self.assertRaisesRegex(RuntimeError, '未解锁'):
                self.nav(task('莫戈街桥前区'))
            del self.hits['ride_locked_10']
            self.hits['ride_nav_chosen'] = (1572, 62)
            self.assertEqual(self.nav(task('莫戈街桥前区')), ('course', (239, 330)))

    def test_wrong_setup_page_hands_off_reason(self):
        self.hits = {'ride_title': (200, 70), 'ride_map': (1600, 60)}
        self.assertIsNone(self.nav(task()))
        self.hits.update({'ride_second': (1695, 952), 'ride_confirm': (1512, 950)})
        self.assertEqual(self.nav(task()), ('ready', None))
        self.hits = {'ride_title': (200, 70), 'ride_map': (1600, 60)}
        self.assertEqual(self.nav(task('四冠街公司分部')), ('ready', None))
        self.assertIsNone(self.nav(task('不存在')))

    def test_approach_ocr_reads_selected_track(self):
        self.hits = {'hud_h': (330, 55)}
        with patch.dict(EVIDENCE, {8: complete(TRACKS[8])}):
            reader = task('四冠街公司分部')
            reader.ocr = lambda **kw: [SimpleNamespace(name=s) for s in lines]
            lines = ['白日大道教堂北区赛道', '皇家骑术竞技赛']
            self.assertIsNone(self.nav(reader))
            lines[0] = '四冠街公司分部赛道'
            self.assertEqual(self.nav(reader), ('near', 'w'))
        self.assertIsNone(self.nav(reader))  # 未补位置时不前进



class FreshFeatureSet:
    """模拟 OK 3.0.26 的 FeatureSet：未经 check_size(frame) 时一律找不到模板。"""

    def __init__(self, names, loads=True):
        self.names, self.loads, self.sized = set(names), loads, False

    def check_size(self, frame):
        self.sized = True
        return self.loads

    def feature_exists(self, name):
        return self.sized and name in self.names


class PreflightTests(unittest.TestCase):
    """PR #34 自动审查：新会话第一次运行骑术时，模板集尚未初始化。"""

    def default_names(self):
        track = riding_tracks.DEFAULT
        return {'sp_auto_' + key for key in riding_tracks.missing(track, lambda key: False, nav=False)}

    def test_fresh_feature_set_is_initialised_before_checking_templates(self):
        features = FreshFeatureSet(self.default_names())
        track, reason = riding_tracks.preflight({}, features, object())
        self.assertIsNone(reason)
        self.assertIs(track, riding_tracks.DEFAULT)
        self.assertTrue(features.sized)

    def test_no_frame_or_unloaded_templates_stop_without_input(self):
        for features, frame in ((FreshFeatureSet(self.default_names()), None),
                                (FreshFeatureSet(self.default_names(), loads=False), object()),
                                (None, object())):
            with self.subTest(frame=frame, features=features):
                track, reason = riding_tracks.preflight({}, features, frame)
                self.assertIsNone(track)
                self.assertIn('未操作', reason)

    def test_other_tracks_still_report_missing_templates(self):
        features = FreshFeatureSet(self.default_names())
        option = next(name for name, tid in riding_tracks.OPTIONS.items() if tid != riding_tracks.DEFAULT.id)
        track, reason = riding_tracks.preflight({riding_tracks.OPTION: option}, features, object())
        self.assertIn('缺少赛道', reason)

    def test_riding_task_initialises_templates_from_a_frame_before_starting(self):
        import sys
        from unittest.mock import patch
        from tests.test_coffee_pending_isolation import _ok_task_modules
        stubs = _ok_task_modules()
        if stubs:
            self.enterContext(patch.dict(sys.modules, stubs))
        from src.tasks import ActivityTask as module

        def base_init(self, *args, **kwargs):
            self.default_config, self.config_type, self.config_description = {}, {}, {}

        started = []
        features = FreshFeatureSet(self.default_names())
        executor = type('Executor', (), {'feature_set': features})()
        # 真实 ok-script 的 BaseTask.executor 是只读属性，用局部属性替身而不是赋值。
        self.enterContext(patch.object(module.RidingTask, 'executor', property(lambda _: executor), create=True))
        with patch.object(module.BaseTask, '__init__', base_init), patch.object(module, 'icon', return_value=None), \
                patch.object(module._ActivityTask, 'run', lambda self: started.append(self.templates)):
            task = module.RidingTask()
            task.config = {**task.default_config, '领取次数': 0}
            task.next_frame = lambda: object()
            task.info_set = lambda *args: None
            task.log_info = lambda *args, **kwargs: None
            task.run()
        self.assertTrue(features.sized)
        self.assertEqual(len(started), 1)


if __name__ == '__main__':
    unittest.main()
