"""用短序列核对入口选择、重复画面和交互次数，不操作窗口。"""
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.daily_flow.modules import activity_nav as nav


class NavigationTests(unittest.TestCase):
    def run_steps(self, mode, events):
        native, task = Mock(), Mock()
        with patch.object(nav, 'observe', side_effect=events[1:]):
            status = nav.navigate(mode, events[0], task, native, Mock(assert_clear=Mock()), Mock(), Mock(), Mock())
        return native, status

    def test_world_or_open_menu_and_no_reentry_after_fast_travel(self):
        for world in (True, False):
            frames = ([('menu','esc')]*3 if world else []) + [
                ('city',(449,598)), ('hub',(960,412)), ('vine',(786,534)), ('travel',(1618,988)),
                ('menu','esc'), ('approach','w'), ('interact','f'), ('approach','w'),
                ('interact','f'), ('ready',None)]
            native,status = self.run_steps('vine', [event for event in frames for _ in range(2)])
            self.assertIsNone(status)
            self.assertEqual(native.send_reward_esc.call_count, int(world))
            self.assertEqual([c.args[0] for c in native.click_client.call_args_list],
                             ['activity_city','activity_hub','activity_vine','activity_travel'])
            self.assertEqual([c.args[:2] for c in native.activity_keys.call_args_list],
                             [(('w',),.12), (('f',),.06)])

    def test_match_label_and_illustration_in_same_column(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        hits = {'activity_coffee': (183, 784), 'activity_riding': (485, 784), 'activity_vine': (790, 784)}

        def hit(key, *args, **kwargs):
            return hits.get(key)

        for mode, point in (('coffee', (203, 544)), ('riding', (491, 528)), ('vine', (786, 534))):
            with self.subTest(mode=mode), patch.object(nav.ROUTES[mode], 'step', return_value=None):
                def observe():
                    return nav.observe(mode, frame, None, hit)

                self.assertIsNone(observe())
                key = 'activity_'+mode+'_art'
                hits[key] = point
                self.assertIsNone(observe())  # 图案仍被遮罩压暗
                x, y = point
                frame[y-25:y+25, x-25:x+25] = 180
                self.assertEqual(observe(), (mode, point))
                label = hits.pop('activity_'+mode)
                self.assertIsNone(observe())
                hits['activity_'+mode] = label
                hits[key] = (x+100, y)
                self.assertIsNone(observe())
                del hits[key]

    def test_card_waits_for_new_frame_and_never_reuses_old_label(self):
        card = ('vine', (786, 534))
        native, task = Mock(), Mock()
        observations = [None, card, card, card, ('travel', (1618, 988)), ('travel', (1618, 988)), ('ready', None)]
        with patch.object(nav, 'observe', side_effect=observations):
            status = nav.navigate('vine', card, task, native, Mock(assert_clear=Mock()), Mock(), Mock(), Mock())
        self.assertIsNone(status)
        self.assertEqual(task.sleep.call_args_list[0].args, (.70,))
        self.assertEqual([call.args[:2] for call in native.click_client.call_args_list],
                         [('activity_vine', card[1]), ('activity_travel', (1618, 988))])
        native, status = self.run_steps('vine', [('vine', (801, 784))]*2)
        self.assertIn('位置异常', status)
        native.click_client.assert_not_called()

    def test_focus_loss_during_card_animation_never_clicks(self):
        native, guard = Mock(), Mock(side_effect=RuntimeError('失焦'))
        with self.assertRaisesRegex(RuntimeError, '失焦'):
            nav.navigate('coffee', ('coffee', (203, 544)), Mock(), native, Mock(), guard, Mock(), Mock())
        native.click_client.assert_not_called()

    def test_approach_stops_without_interaction_and_no_blind_click(self):
        native,status = self.run_steps('coffee',[('approach','w')]*20)
        self.assertIn('停止前进',status)
        self.assertEqual(native.activity_keys.call_count,8)
        native,status = self.run_steps('riding',[('course',(1490,990))]*2)
        self.assertIn('位置异常',status)
        native.click_client.assert_not_called()
