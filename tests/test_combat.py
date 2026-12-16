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

    def test_confirmed_objective_end_outweighs_remaining_combat_hud(self):
        self.draw_lights()
        self.assertTrue(self.detect()['ultimate_ready'])
        self.markers.add('objective_done')
        result = self.detect()
        self.assertEqual(result['page'], 'settlement')
        self.assertFalse(any(result[k] for k in ('ultimate_ready', 'skill_ready', 'parry', 'dodge')))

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

    def test_unknown_is_not_release_or_rearm(self):
        d, evidence = self.player, self.c.SkillEvidence()
        ready = dict(self.frame, layout=0)
        dark = dict(ready, ultimate_ready=False)
        config = {'大招 Q': True}
        self.assertIsNone(d.next_action(ready, config, 0))
        self.assertEqual(d.next_action(ready, config, .1), 'ultimate_ready')
        evidence.attempted('ultimate_ready', .1)
        d.next_action(dark, config, .2)
        d.next_action(dark, config, .3)
        ambiguous = {'page': 'unknown'}
        self.assertIsNone(d.next_action(ambiguous, config, .4))
        evidence.observe(ambiguous, .4)
        self.assertEqual(evidence.unknown['ultimate_ready'], 1)
        self.assertIsNone(d.next_action(dict(dark, layout=60), config, .5))
        self.assertIsNone(d.next_action(dict(ready, layout=60), config, .6))
        self.assertIsNone(d.next_action(dict(ready, layout=60), config, 1.1))

    def test_lit_around_effect_is_not_success(self):
        evidence = self.c.SkillEvidence()
        self.assertEqual(evidence.attempts['ultimate_ready'], 0)
        evidence.observe(self.frame, 1)
        evidence.attempted('ultimate_ready', 2)
        evidence.observe(dict(self.frame, ultimate_ready=False), 2.2)
        self.assertEqual(evidence.unknown['ultimate_ready'], 0)
        evidence.observe({'page': 'cinematic'}, 2.3)
        self.assertEqual(evidence.unknown['ultimate_ready'], 1)
        self.assertIn('回执不明1', evidence.report())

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

    def test_press_failure_still_releases_and_failed_preflight_is_not_attempt(self):
        from unittest.mock import Mock, patch
        device, attempt = Mock(), Mock()
        native = SimpleNamespace(_key_controller=lambda k: (device, k),
                                 clickable=lambda: None)
        fake = {'win32api': SimpleNamespace(GetAsyncKeyState=lambda _: 0),
                'win32gui': SimpleNamespace()}
        with patch.dict('sys.modules', fake):
            stop = Mock(side_effect=RuntimeError('paused'))
            with self.assertRaisesRegex(RuntimeError, 'paused'):
                self.c.send_action(native, 'ultimate_ready', stop, on_attempt=attempt)
            attempt.assert_not_called()
            device.press.assert_not_called()
            device.press.side_effect = OSError('input failure after dispatch began')
            with self.assertRaises(OSError):
                self.c.send_action(native, 'ultimate_ready', lambda: None, on_attempt=attempt)
        attempt.assert_called_once_with()
        device.release.assert_called_once_with('q')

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
        def fake_send(native, flag, guard, *, on_attempt):
            guard()
            on_attempt()
            calls.append((flag, now[0]))
        with acquire_window_lease() as lease, patch('time.monotonic', side_effect=lambda: now[0]), \
                patch.object(self.c.Player, 'step', side_effect=sequence), \
                patch.object(self.c, 'send_action', side_effect=fake_send):
            message = self.c.run_combat(task, driver, lease, SimpleNamespace(assert_clear=Mock()))
        self.assertIn('已停止', message)
        self.assertEqual(calls, [('ultimate_ready', .5), ('skill_ready', 2.5)])

    def test_attack_hold_retries_only_release_after_backend_exception(self):
        from unittest.mock import Mock, patch

        device, timer = Mock(), Mock()
        device.release.side_effect = [OSError('injected release failure'), None]
        hold = self.c.AttackHold(Mock(return_value=timer))
        with patch.object(self.c, '_controller', return_value=lambda key: (device, 'left')):
            self.assertTrue(hold.start(object(), lambda: None))
            with self.assertRaisesRegex(RuntimeError, '普攻释放失败'):
                hold.stop()
            with self.assertRaisesRegex(RuntimeError, '普攻释放失败'):
                hold.start(object(), lambda: None)
        self.assertIsNone(hold.release_call)
        device.press.assert_called_once_with('left')
        self.assertEqual([('left',), ('left',)], [c.args for c in device.release.call_args_list])

    def test_nonblocking_attack_is_released_on_next_state_or_interruption(self):
        from unittest.mock import Mock, patch
        from src.daily_flow.actions import acquire_window_lease

        class Fuse:
            def __init__(self, duration, fn, args):
                self.fire = lambda: fn(*args)
            def cancel(self):
                pass
            def start(self):
                fuses.append(self)

        idle = dict(self.frame, ultimate_ready=False, skill_ready=False)
        defense = dict(idle, parry=True)
        for ending in ('defense', 'pause', 'focus', 'stop', 'error', 'cinematic', 'stall'):
            with self.subTest(ending=ending):
                fuses, events, captures = [], [], [0]
                hold = self.c.AttackHold(Fuse)
                window = SimpleNamespace(hwnd=7)
                driver = SimpleNamespace(hwnd_window=window, target=7, size=(1920, 1080), check=Mock())
                executor = SimpleNamespace(feature_set=Mock(), method=SimpleNamespace(hwnd_window=window),
                                           check_enabled=Mock(), _last_frame_time=1.0)
                config = {self.c.ATTACK: True, self.c.OPTIONAL['parry']: True, '总超时（秒）': 30}
                task = SimpleNamespace(executor=executor, config=config, info_set=Mock(), sleep=Mock())
                device = SimpleNamespace(press=lambda _: events.append('down'),
                                         release=lambda _: events.append('up'))

                def take():
                    captures[0] += 1
                    if captures[0] == 3:
                        self.assertEqual(events, ['down'])
                        if ending == 'pause':
                            task.paused = True
                        elif ending == 'focus':
                            driver.check.side_effect = RuntimeError('lost focus')
                        elif ending in ('stop', 'error'):
                            raise RuntimeError(ending)
                        elif ending == 'stall':
                            fuses[-1].fire()  # simulate expiry while capture has not returned
                            self.assertEqual(events, ['down', 'up'])
                    executor._last_frame_time += 1
                    return SimpleNamespace(shape=(1080, 1920, 3))

                task.next_frame = take
                ending_page = {'page': 'error', 'label': 'error'}
                states = iter((idle, idle, defense if ending == 'defense'
                               else {'page': 'cinematic'} if ending == 'cinematic'
                               else ending_page, ending_page))
                with acquire_window_lease() as lease, patch.object(self.c, 'AttackHold', return_value=hold), \
                        patch.object(self.c, '_controller', return_value=lambda _: (device, 'mouse')), \
                        patch.object(self.c, 'prompt_regions', return_value={}), \
                        patch.object(self.c.Player, 'step', side_effect=lambda *_: next(states)):
                    if ending in ('pause', 'focus', 'stop', 'error'):
                        with self.assertRaises(RuntimeError):
                            self.c.run_combat(task, driver, lease, SimpleNamespace(assert_clear=Mock()))
                    else:
                        self.c.run_combat(task, driver, lease, SimpleNamespace(assert_clear=Mock()))
                self.assertEqual(events, ['down', 'up'])
                fuses[-1].fire()
                self.assertEqual(events, ['down', 'up'])

    def test_optional_prompt_without_template_stops(self):
        from unittest.mock import Mock
        features = Mock()
        features.feature_exists.return_value = False
        self.assertEqual(self.c.prompt_regions(features, {}), {})
        with self.assertRaises(RuntimeError):
            self.c.prompt_regions(features, {self.c.OPTIONAL['parry']: True})
