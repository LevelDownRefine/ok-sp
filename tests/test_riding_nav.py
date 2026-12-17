"""骑术入口的同帧证据与冲突检查；不向游戏发送输入。"""
from types import SimpleNamespace
import unittest

try:
    import numpy as np
    from src.daily_flow.modules.riding_nav import AREAS, step
except ModuleNotFoundError as error:
    if error.name not in ('cv2', 'numpy'):
        raise
    np = None


@unittest.skipIf(np is None, '需要 OK 便携包视觉库')
class RidingNavigationTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.hits = {}

    def find(self, name, *args, **kwargs):
        return self.hits.get(name)

    def observe(self, task=None):
        return step(self.frame, task, self.find)

    def test_map_target_and_selected_district(self):
        self.hits = {'ride_nav_places': (151, 157), 'ride_nav_target': (239, 330),
                     'ride_nav_first': (1539, 62), 'ride_nav_travel': (1617, 989)}
        self.frame[315:346, 123:355] = 215
        self.frame[970:1008, 1560:1675] = 215
        self.assertEqual(self.observe(), ('course', (239, 330)))
        self.hits['ride_nav_chosen'] = (1572, 62)
        self.assertIsNone(self.observe())
        del self.hits['ride_nav_first']
        self.assertIsNone(self.observe())
        self.hits['ride_nav_district'] = (1480, 134)
        self.assertIsNone(self.observe())
        self.frame[305:315, 67:341] = 195
        self.assertEqual(self.observe(), ('travel', (1617, 989)))
        self.hits['hud_h'] = (335, 54)
        self.assertIsNone(self.observe())
        del self.hits['hud_h']
        self.frame[970:1008, 1560:1675] = 0
        self.assertIsNone(self.observe())
        self.assertEqual(set(AREAS), {'course', 'travel'})

    def test_approach_requires_aligned_sign_or_two_complete_texts(self):
        self.hits = {'hud_h': (330, 55), 'ride_nav_floating': (739, 250), 'ride_nav_race': (741, 288)}
        self.assertEqual(self.observe(), ('near', 'w'))
        self.hits['ride_nav_floating'] = (624, 250)
        self.assertIsNone(self.observe())
        del self.hits['ride_nav_floating']
        task = SimpleNamespace(ocr=lambda **kw: [SimpleNamespace(name=s) for s in lines])
        lines = ['皇家骑术竞技赛']
        self.assertIsNone(self.observe(task))
        lines.insert(0, '白日大道教堂北区赛道')
        self.assertEqual(self.observe(task), ('near', 'w'))
        self.hits['ride_nav_key'] = (945, 564)
        self.assertIsNone(self.observe(task))

    def test_dialogue_f_must_not_select_leave(self):
        self.hits = {'ride_nav_key': (945, 564), 'ride_nav_talk': (1111, 564), 'hud_h': (335, 54)}
        self.frame[509:583, 1009:1251] = 235
        self.assertEqual(self.observe(), ('talk', 'f'))
        self.hits.update({'ride_nav_join': (1130, 527), 'ride_nav_leave': (1058, 602)})
        self.assertIsNone(self.observe())
        del self.hits['ride_nav_talk']
        self.hits['ride_nav_key'] = (945, 602)
        self.assertIsNone(self.observe())
        self.hits['ride_nav_key'] = (945, 526)
        self.assertIsNone(self.observe())
        del self.hits['hud_h']
        self.assertEqual(self.observe(), ('join', 'f'))
        del self.hits['ride_nav_leave']
        self.assertIsNone(self.observe())

    def test_ready_handoff_requires_actual_selected_course_and_confirmation(self):
        self.hits = {k: (1, 1) for k in ('ride_title', 'ride_stage', 'ride_select', 'ride_first')}
        self.assertIsNone(self.observe())
        self.hits['ride_confirm'] = (1512, 950)
        self.assertEqual(self.observe(), ('ready', None))
        del self.hits['ride_stage']
        self.assertIsNone(self.observe())
