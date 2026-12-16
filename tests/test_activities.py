import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from src.daily_flow.activities import continuation, point_allowed, run_activity
from src.daily_flow.actions import acquire_window_lease


class ActivityCases(unittest.TestCase):
    def test_repeat_is_bounded_and_conflicts_stop(self):
        end = dict(page='result', won=True, next=None, last=None, again=(964,984))
        self.assertIsNone(continuation(end, True, 5, False))
        self.assertIsNone(continuation(end, True, 0, True))
        self.assertIsNone(continuation(dict(end, won=False), True, 4, True))
        self.assertIsNone(continuation(dict(end, last=False), True, 4, True))
        self.assertEqual(continuation(end, True, 4, True), ('重新挑战',(964,984)))
        step = dict(end, next=(400,900))
        self.assertEqual(continuation(step, True, 3, False), ('下一关',(400,900)))
        self.assertIsNone(continuation(step, False, 3, False))
        self.assertIsNone(continuation(step, True, 3, True))

    def test_no_claim_or_shop_purchase(self):
        self.assertTrue(point_allowed('vine','shop',(1185,963)))
        for page in ('shop','hand','unknown','result'):
            for point in ((1315,988),(740,947)):
                self.assertFalse(point_allowed('vine',page,point))
        self.assertFalse(point_allowed('coffee','beans',(1295,989)))
        self.assertFalse(point_allowed('riding','setup',(1220,989)))

    def simulate(self, views):
        window = SimpleNamespace(hwnd=5)
        native = SimpleNamespace(hwnd_window=window, target=5, size=(1920,1080), check=Mock(),
                                 click_client=Mock(), activity_keys=Mock())
        executor = SimpleNamespace(method=SimpleNamespace(hwnd_window=window),
                                   feature_set=Mock(), _last_frame_time=0)
        def next_frame():
            executor._last_frame_time += 1
            return SimpleNamespace(shape=(1080,1920,3))
        config = {'总超时（秒）': 120, '末关额外次数': 0, '当前关为末关': False, '通关后进入下一关': False}
        task = SimpleNamespace(executor=executor, next_frame=next_frame, config=config,
                               info_set=Mock(), sleep=Mock())
        player = SimpleNamespace(step=Mock(side_effect=views))
        with acquire_window_lease() as lease:
            result = run_activity(task, native, lease, SimpleNamespace(assert_clear=Mock()),
                                  'coffee', lambda: player, ())
        return native,result

    def test_no_second_click_without_receipt(self):
        click = {'page':'beans','label':'小杯','click':(1506,503)}
        end = {'page':'result','won':True,'again':(960,987)}
        native,status = self.simulate([click,click,click,click,{'page':'transition'},click,click,end])
        self.assertIn('结算',status)
        self.assertEqual(native.click_client.call_count,1)
        native.activity_keys.assert_not_called()
        native,_ = self.simulate([end])
        native.click_client.assert_not_called()
