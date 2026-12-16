"""离线合成图和模板替身，不接触窗口或输入设备。"""
from types import SimpleNamespace
import unittest

try:
    import numpy as np
    from src.daily_flow.modules.combat import Player
except ModuleNotFoundError as error:
    if error.name != 'numpy':
        raise
    np = None


@unittest.skipIf(np is None, '需要 NumPy')
class CombatReadTests(unittest.TestCase):
    def setUp(self):
        self.player = Player()
        self.image = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.markers = {'clock', 'objective', 'e_key', 'shift', 'q_key', 'q_lit', 'e_lit'}
        self.dx = 0

    def detect(self):
        def hit(name, x, y, r, b, threshold):
            self.assertTrue(0 <= x < r <= 1920 and 0 <= y < b <= 1080)
            self.assertLessEqual((r-x)*(b-y), 256000)
            key = name.removeprefix('combat_')
            if key in self.markers:
                return (1768+self.dx, 897) if key == 'e_key' else ((x+r)//2, (y+b)//2)
        return self.player.step(self.image, SimpleNamespace(ocr=None), hit)

    def draw_lights(self):
        x, y = 1694+self.dx, 975
        yy, xx = np.ogrid[-45:46, -45:46]
        radius = xx**2+yy**2
        region = self.image[y-45:y+46,x-45:x+46]
        region[(36**2 < radius) & (radius < 43**2)] = (18, 119, 250)
        region[radius < 14**2] = 240
        self.image[856:892, 1790+self.dx:1824+self.dx] = 240

    def test_partial_and_noncombat_frames_cannot_request_actions(self):
        self.draw_lights()
        for absent in ('clock', 'objective', 'e_key', 'shift'):
            self.markers.remove(absent)
            result = self.detect()
            self.assertEqual(result['page'], 'unknown')
            self.assertFalse(any(result[k] for k in ('parry', 'dodge', 'ultimate_ready', 'skill_ready')))
            self.markers.add(absent)
        self.dx = 30
        self.assertEqual(self.detect()['page'], 'unknown')
        self.image = self.image[:900]
        self.assertEqual(self.detect()['page'], 'unknown')

    def test_both_layouts_and_alt_icon(self):
        for self.dx in (0, 60):
            self.image.fill(0)
            self.draw_lights()
            read = self.detect()
            self.assertTrue(read['ultimate_ready'] and read['skill_ready'])
            self.assertFalse(read['parry'] or read['dodge'])
            self.markers.add('q_alt')
            self.assertFalse(self.detect()['ultimate_ready'])
            self.markers.remove('q_alt')

    def test_brightness_alone_cannot_trigger(self):
        self.draw_lights()
        self.markers.remove('q_lit')
        self.assertFalse(self.detect()['ultimate_ready'])
        self.markers.add('q_lit')
        self.image[930:1021, 1649:1739] = 0
        self.image[959:991, 1678:1710] = 240
        self.image[972:973,1734] = (2,120,240)
        self.assertFalse(self.detect()['ultimate_ready'])
        self.image.fill(0)
        self.assertFalse(self.detect()['skill_ready'])

    def test_prompts_are_opt_in_and_unambiguous(self):
        self.markers.update(('parry_prompt','dodge_prompt'))
        self.assertFalse(self.detect()['parry'] or self.detect()['dodge'])
        self.player = Player({'parry': (840,310,950,430), 'dodge': (940,310,1050,430)})
        self.assertEqual(self.detect()['page'], 'unknown')
        self.markers.remove('parry_prompt')
        self.assertTrue(self.detect()['dodge'])
        self.markers.remove('dodge_prompt')
        self.markers.add('parry_prompt')
        self.assertTrue(self.detect()['parry'])
        with self.assertRaises(ValueError):
            Player({'parry': (0,0,1920,1080)})


@unittest.skipIf(np is None, "需要 NumPy")
class DecisionTests(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.modules import combat
        self.c = combat
        self.player = combat.Decision()
        self.config = {'大招 Q': True, '技能 E': True}
        self.frame = dict(page='combat', parry=False, dodge=False, ultimate_ready=True, skill_ready=True)

    def test_priority_rearm_and_attack_confirmation(self):
        step = self.player.next_action
        self.assertIsNone(step(self.frame, self.config, 1))
        self.assertEqual(step(self.frame, self.config, 1.04), 'ultimate_ready')
        self.assertIsNone(step(self.frame, self.config, 1.1))
        self.assertEqual(step(self.frame, self.config, 2), 'skill_ready')
        self.assertIsNone(step(self.frame, self.config, 3))
        self.config[self.c.ATTACK] = 'true'
        self.assertIsNone(step(self.frame, self.config, 4))
        self.config[self.c.ATTACK] = True
        self.assertEqual(step(self.frame, self.config, 5), 'attack')
        self.assertIsNone(step({'page': 'unknown'}, self.config, 6))
        self.assertIsNone(step(self.frame, self.config, 7))
        self.assertEqual(step(self.frame, self.config, 8), 'attack')
        for i in range(3):
            step(dict(self.frame, ultimate_ready=False), self.config, 9+i)
        self.assertIsNone(step(self.frame, self.config, 12))
        self.assertEqual(step(self.frame, self.config, 13), 'ultimate_ready')

    def test_prompt_priority_and_no_retrigger(self):
        for key in self.c.OPTIONAL:
            d = self.c.Decision()
            frame = dict(self.frame, **{key: True})
            self.config[self.c.OPTIONAL[key]] = True
            self.assertIsNone(d.next_action(frame, self.config, 1))
            self.assertEqual(d.next_action(frame, self.config, 1.1), key)
            self.assertIsNone(d.next_action(frame, self.config, 2))

    def test_stop_after_press_releases_even_without_focus(self):
        from unittest.mock import Mock, patch
        for key in ('attack', 'parry', 'dodge', 'ultimate_ready', 'skill_ready'):
            device = Mock()
            native = SimpleNamespace(target=7, size=(1920,1080), clickable=lambda: True,
                                     _key_controller=lambda k:(device,k), get_mouse_button=lambda k:k)
            def guard():
                if device.press.called:
                    raise RuntimeError('焦点已丢失')
            fake = {'win32api': SimpleNamespace(GetAsyncKeyState=lambda _:0),
                    'win32gui': SimpleNamespace(GetCursorPos=lambda:(50,50), ScreenToClient=lambda h,p:p,
                                                WindowFromPoint=lambda p:7),
                    'pynput': SimpleNamespace(mouse=SimpleNamespace(Controller=lambda:device))}
            with patch.dict('sys.modules', fake), self.assertRaisesRegex(RuntimeError, '焦点已丢失'):
                self.c.send_action(native, key, guard)
            button, duration = self.c.KEYS[key]
            device.press.assert_called_once_with(button)
            device.release.assert_called_once_with(button)
            self.assertLessEqual(duration, .10)

    def test_lease_run_stops_on_cinematic_and_exit(self):
        from unittest.mock import Mock, patch
        from src.daily_flow.actions import acquire_window_lease
        window = SimpleNamespace(hwnd=8)
        driver = SimpleNamespace(hwnd_window=window, target=8, size=(1920, 1080), check=Mock())
        executor = SimpleNamespace(feature_set=Mock(), method=SimpleNamespace(hwnd_window=window),
                                   check_enabled=Mock(), _last_frame_time=1.0)
        task = SimpleNamespace(executor=executor, info_set=Mock(), config={**self.config, '总超时（秒）': 90})
        now = [0.]
        def next_frame():
            executor._last_frame_time += 1
            return SimpleNamespace(shape=(1080, 1920, 3))
        task.next_frame = next_frame
        task.sleep = lambda _: now.__setitem__(0, now[0]+.5)
        unknown = {'page': 'unknown'}
        sequence = [self.frame, self.frame, unknown, unknown, self.frame, self.frame] + [unknown]*15
        calls = []
        def fake_send(native, flag, guard):
            guard()
            calls.append((flag, now[0]))
        with acquire_window_lease() as lease, patch('time.monotonic', side_effect=lambda: now[0]), \
                patch.object(self.c.Player, 'step', side_effect=sequence), \
                patch.object(self.c, 'send_action', side_effect=fake_send):
            message = self.c.run_combat(task, driver, lease, SimpleNamespace(assert_clear=Mock()))
        self.assertIn('已停止', message)
        self.assertEqual(calls, [('ultimate_ready', .5), ('skill_ready', 2.5)])

    def test_optional_prompt_without_template_stops(self):
        from unittest.mock import Mock
        features = Mock()
        features.feature_exists.return_value = False
        self.assertEqual(self.c.prompt_regions(features, {}), {})
        with self.assertRaises(RuntimeError):
            self.c.prompt_regions(features, {self.c.OPTIONAL['parry']: True})
