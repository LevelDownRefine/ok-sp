import importlib.util
import itertools
from pathlib import Path
import sys
from threading import Event
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily import ROAM, TRAIN, UNKNOWN, Item, Observation
from src.inspection import MODULES, PRIVATE_MAIL, DailyInspection
from src.rewards import MAIL


def reading(page):
    return Observation(page, (Item('数值', '读数', '合成'),))


def states(observation):
    return {i.name: i.value for i in observation.items if i.group == '模块'}


class Stopped(Exception):
    pass


class Exiting(Exception):
    pass


def load_task(**enabled):
    import src

    class Base:
        def __init__(self):
            self.default_config, self.config_type = {}, {}
            self.exit_after_task = False
            self.executor = SimpleNamespace(feature_set=None, check_enabled=Mock(), exit_event=Event())
            self.ocr = Mock(return_value=[])
            self.info_set, self.sleep, self.log_warning = Mock(), Mock(), Mock()

    ok, kit, reader, errors = (ModuleType(name) for name in
                               ('ok', 'ok.ui.qt.kit', 'src.read_daily', 'ok.task.exceptions'))
    ok.BaseTask = Base
    ok.og = SimpleNamespace(my_app=SimpleNamespace(ready=SimpleNamespace(emit=Mock())))
    errors.FinishedException, errors.TaskDisabledException = Exiting, Stopped
    kit.icon = lambda name: name
    reader.analyze = Mock()
    with patch.dict(sys.modules, {'ok': ok, 'ok.ui.qt.kit': kit, 'src.read_daily': reader,
                                 'ok.task.exceptions': errors}):
        file = Path(src.__file__).parent/'tasks'/'DailyInspectionTask.py'
        spec = importlib.util.spec_from_file_location('test_daily_inspection_entry', file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    obj = module.DailyInspectionTask()
    obj.config = dict(obj.default_config)
    obj.config.update(dict.fromkeys(MODULES, False))
    obj.config.update(enabled)
    obj.executor.next_frame = Mock()
    ticks = itertools.count()
    module.monotonic = lambda: next(ticks)/10
    return obj, reader.analyze, ok.og.my_app.ready.emit


class InspectionTest(unittest.TestCase):
    def test_all_disabled_has_no_capture_or_ocr(self):
        task, analyze, emit = load_task()
        task.run()
        task.executor.next_frame.assert_not_called()
        analyze.assert_not_called()
        self.assertEqual(set(states(emit.call_args.args[1]).values()), {'未启用'})
        self.assertIn('未额外采集或识别画面', emit.call_args.args[1].note)

    def test_failure_between_modules_keeps_other_confirmation(self):
        task, analyze, emit = load_task(**{'活动签到': True, '历练': True})
        task.executor.next_frame.side_effect = [SimpleNamespace(size=1) for _ in range(6)]
        sign, train = reading('开幕签到'), reading(TRAIN)
        analyze.side_effect = [(sign, None, None), (sign, None, None), RuntimeError('never log private text'),
                               (reading(ROAM), None, None), (train, None, None), (train, None, None)]
        task.run()
        report = emit.call_args.args[1]
        self.assertEqual(states(report)['活动签到'], '本轮已观察')
        self.assertEqual(states(report)['历练'], '本轮已观察')
        self.assertEqual(states(report)['城中漫游（基础只读）'], '未启用')
        self.assertFalse(any(i.name == '城中漫游 · 数值' for i in report.items))
        self.assertNotIn('private text', str(task.log_warning.call_args))
        self.assertFalse(task.log_warning.call_args.kwargs['screenshot'])
        self.assertIn('跳过 1 次', report.note)

    def test_a_missed_frame_breaks_confirmation_without_undoing_other_module(self):
        tracker = DailyInspection(('活动签到', '历练'))
        sign, train = reading('开幕签到'), reading(TRAIN)
        tracker.add(sign)
        tracker.add(sign)
        tracker.add(train)
        tracker.miss()
        tracker.add(train)
        self.assertEqual(states(tracker.summary())['活动签到'], '本轮已观察')
        self.assertEqual(states(tracker.summary())['历练'], '未确认')
        self.assertFalse(tracker.complete())
        tracker.add(train)
        self.assertTrue(tracker.complete())

    def test_private_mail_runs_only_crops_and_defers_other_selected_items(self):
        import numpy as np
        task, analyze, emit = load_task(**{PRIVATE_MAIL: True, '活动签到': True})
        frame = np.zeros((270, 480, 3), dtype=np.uint8)
        frame[140, 200] = 255
        frame[70, 50] = 255
        for x, y in ((.068, .063), (.367, .725), (.197, .911), (.877, .911)):
            frame[int(y*270), int(x*480)] = 100
        task.executor.next_frame.side_effect = [frame, frame.copy()]

        def do_analyze(image, features, read):
            self.assertEqual(image.shape, (270, 480, 3))
            list(read(image))
            return reading(MAIL), None, None

        analyze.side_effect = do_analyze
        task.run()
        self.assertEqual(task.ocr.call_count, 8)
        for call in task.ocr.call_args_list:
            self.assertEqual(int(call.kwargs['frame'].max()), 100)
            self.assertFalse(call.kwargs['log'])
            self.assertFalse(call.kwargs['screenshot'])
        report = states(emit.call_args.args[1])
        self.assertEqual(report[PRIVATE_MAIL], '本轮已观察')
        self.assertEqual(report['活动签到'], '未运行')

    def test_stop_finished_or_native_exit_not_swallowed(self):
        for stop in (Stopped, Exiting, KeyboardInterrupt):
            with self.subTest(stop=stop):
                task, analyze, emit = load_task(**{'历练': True})
                task.executor.next_frame.return_value = SimpleNamespace(size=1)
                analyze.side_effect = stop
                with self.assertRaises(stop):
                    task.run()
                emit.assert_not_called()
        for cli in (True, False):
            task, analyze, emit = load_task()
            task.exit_after_task = cli
            task.config['Exit After Task'] = not cli
            with self.assertRaises(Stopped):
                task.run()
            task.executor.next_frame.assert_not_called()
            emit.assert_not_called()

    def test_mode_change_inside_reader_cancels_without_full_frame(self):
        task, analyze, emit = load_task(**{'历练': True})
        task.executor.next_frame.return_value = SimpleNamespace(size=1)

        def toggled(frame, _, read):
            task.config[PRIVATE_MAIL] = True
            read(frame)

        analyze.side_effect = toggled
        with self.assertRaises(Stopped):
            task.run()
        task.ocr.assert_not_called()
        emit.assert_not_called()
        self.assertFalse(task.log_warning.call_args.kwargs['screenshot'])

    def test_framework_exit_after_read_suppresses_summary(self):
        task, analyze, emit = load_task(**{'历练': True})
        task.executor.next_frame.side_effect = [SimpleNamespace(size=1), SimpleNamespace(size=1)]

        def ending(*_):
            if analyze.call_count == 2:
                task.executor.exit_event.set()
            return reading(TRAIN), None, None

        analyze.side_effect = ending
        with self.assertRaises(Exiting):
            task.run()
        emit.assert_not_called()

    def test_duplicate_capture_object_and_single_item_selection(self):
        task, analyze, emit = load_task(**{'历练': True})
        frame = SimpleNamespace(size=1)
        task.executor.next_frame.side_effect = [frame, frame, SimpleNamespace(size=1), SimpleNamespace(size=1)]
        analyze.return_value = reading(TRAIN), None, None
        task.run()
        self.assertEqual(analyze.call_count, 3)
        self.assertEqual(states(emit.call_args.args[1])['历练'], '本轮已观察')
