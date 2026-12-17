"""分组联动与目标解析；不创建真实任务或输入设备。"""
from types import SimpleNamespace
from unittest import TestCase

from src.daily_flow.modules.training_options import (
    CHOOSE, DEFAULT_GROUP, EXERCISE, GROUPS, OFF, TARGET, configure, selected,
)


class TrainingOptionsTests(TestCase):
    def configured(self, daily):
        task = SimpleNamespace(default_config={}, config_type={}, config_description={})
        configure(task, daily=daily)
        return task

    def test_defaults_and_no_implicit_migration(self):
        for daily, expected in ((True, OFF), (False, EXERCISE)):
            task = self.configured(daily)
            self.assertEqual(selected(task.default_config, daily=daily), expected)
            self.assertEqual(selected({}, daily=daily), expected)
            self.assertEqual(task.default_config[TARGET], OFF if daily else DEFAULT_GROUP)
            for bad in ('', None, EXERCISE, '未知分类', []):
                config = {**task.default_config, TARGET: bad}
                self.assertIsNone(selected(config, daily=daily))
            self.assertIsNone(selected({TARGET: DEFAULT_GROUP}, daily=daily))

    def test_submenus_follow_the_active_group_only(self):
        task = self.configured(True)
        parent = task.config_type[TARGET]
        self.assertEqual(parent['options'], [OFF, *GROUPS])
        self.assertNotIn(OFF, parent['sub_configs'])
        config = task.default_config.copy()
        for group, choices in GROUPS.items():
            self.assertEqual(parent['sub_configs'][group], [group])
            self.assertEqual(task.config_type[group]['options'], [CHOOSE, *choices])
            config[TARGET] = group
            self.assertIsNone(selected(config, daily=True))
            for name in choices:
                config[group] = name
                self.assertEqual(selected(config, daily=True), name)
        config[TARGET] = OFF
        self.assertEqual(selected(config, daily=True), OFF)
        self.assertIn('不自动开战', task.config_description['重案回顾'])

    def test_stale_other_group_and_bad_child_are_never_used(self):
        for daily in (True, False):
            config = self.configured(daily).default_config.copy()
            config[DEFAULT_GROUP] = EXERCISE
            other = next(group for group in GROUPS if group != DEFAULT_GROUP)
            config[TARGET] = other
            self.assertIsNone(selected(config, daily=daily))
            for invalid in (None, '', CHOOSE, EXERCISE, ['错误选项']):
                config[other] = invalid
                self.assertIsNone(selected(config, daily=daily))
            config[TARGET] = DEFAULT_GROUP
            self.assertEqual(selected(config, daily=daily), EXERCISE)
