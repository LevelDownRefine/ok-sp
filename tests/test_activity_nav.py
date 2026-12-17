"""用短序列核对入口选择、重复画面和交互次数，不操作窗口。"""
import unittest
from unittest.mock import Mock, patch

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
                ('city',(449,598)), ('hub',(960,412)), ('vine',(801,784)), ('travel',(1618,988)),
                ('menu','esc'), ('approach','w'), ('interact','f'), ('approach','w'),
                ('interact','f'), ('ready',None)]
            native,status = self.run_steps('vine', [event for event in frames for _ in range(2)])
            self.assertIsNone(status)
            self.assertEqual(native.send_reward_esc.call_count, int(world))
            self.assertEqual([c.args[0] for c in native.click_client.call_args_list],
                             ['activity_city','activity_hub','activity_vine','activity_travel'])
            self.assertEqual([c.args[:2] for c in native.activity_keys.call_args_list],
                             [(('w',),.12), (('f',),.06)])

    def test_approach_stops_without_interaction_and_no_blind_click(self):
        native,status = self.run_steps('coffee',[('approach','w')]*20)
        self.assertIn('停止前进',status)
        self.assertEqual(native.activity_keys.call_count,8)
        native,status = self.run_steps('riding',[('course',(1490,990))]*2)
        self.assertIn('位置异常',status)
        native.click_client.assert_not_called()
