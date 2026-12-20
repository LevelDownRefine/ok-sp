"""独立「自动历练」的场数设置、核验场数与停止原因显示。只用替身，不开界面、不发输入。"""
import unittest
from unittest.mock import patch

from tests import test_training_cost_display as display

tr = display.tr


@unittest.skipIf(tr is None, '需要 NumPy')
class StandaloneRunsTests(display.StandaloneTrainingDisplayTests):
    # 复用父类的 TrainingTask 构造与替身，不重复运行父类测试。
    test_new_config_is_single_and_description_matches = None
    test_estimate_is_shown_before_training_and_reasons_block_promise = None

    def info(self):
        return dict(c.args for c in self.task.info_set.call_args_list)

    def test_old_standalone_config_gets_single_run_defaults(self):
        self.assertEqual((self.task.default_config[tr.RUNS], self.task.default_config[tr.BUDGET]), (1, 0))
        # OK Config.verify_config 对缺失键补默认值、保留类型相符的旧值，结果等同于下面的合并。
        old = {**self.task.default_config, tr.ALLOW: True, tr.RATE: tr.DOUBLE}
        plan = tr.estimate(old)
        self.assertEqual((plan.runs, plan.max_runs, plan.max_energy), (1, 1, 60))
        self.assertIn('单场', plan.text())

    def test_run_passes_receipt_and_shows_verified_rounds_and_reason(self):
        def train(task, *args, receipt, **kwargs):
            receipt.planned_runs = 3
            receipt.submitted = receipt.verified = receipt.exited = True
            receipt.later_rounds.append(tr.TrainingReceipt(entered=True, submitted=True, verified=True, exited=True))
            return '第 1 场：已核验\n第 2 场：已核验\n预算或剩余精力不足以领取下一场，已停止'

        self.task.config = {**self.task.default_config, tr.ALLOW: True, tr.RUNS: 3, tr.BUDGET: 60}
        with patch.object(tr, 'run_training', side_effect=train):
            self.task.run()
        info = self.info()
        self.assertIn('2 场', info[tr.ESTIMATE])
        self.assertEqual(info[tr.VERIFIED], '2/3')
        self.assertEqual(info[tr.STOP], '预算或剩余精力不足以领取下一场，已停止')

    def test_full_plan_has_no_stop_reason_and_takeover_shows_reason(self):
        def done(task, *args, receipt, **kwargs):
            receipt.submitted = receipt.verified = receipt.exited = True
            return '已按单倍提交'

        self.task.config = {**self.task.default_config, tr.ALLOW: True}
        with patch.object(tr, 'run_training', side_effect=done):
            self.task.run()
        self.assertEqual(self.info()[tr.VERIFIED], '1/1')
        self.assertNotIn(tr.STOP, self.info())
        self.task.info_set.reset_mock()
        with patch.object(tr, 'run_training', return_value='无入场前精力基线或未授权，战斗已停止，未领取或放弃奖励'):
            self.task.run()
        self.assertEqual(self.info()[tr.VERIFIED], '0/1')
        self.assertIn('未领取', self.info()[tr.STOP])

    def test_error_mid_chain_shows_count_and_reason_then_propagates(self):
        def fail(task, *args, receipt, **kwargs):
            receipt.planned_runs = 3
            receipt.submitted = receipt.verified = receipt.exited = True
            receipt.later_rounds.append(tr.TrainingReceipt(entered=True, submitted=True))
            raise RuntimeError('领取结果未明')

        self.task.config = {**self.task.default_config, tr.ALLOW: True, tr.RUNS: 3, tr.BUDGET: 90}
        with patch.object(tr, 'run_training', side_effect=fail), self.assertRaisesRegex(RuntimeError, '未明'):
            self.task.run()
        self.assertEqual(self.info()[tr.VERIFIED], '1/3')
        self.assertEqual(self.info()[tr.STOP], '领取结果未明')

    def test_invalid_multi_run_budget_stops_before_input(self):
        self.task.config = {**self.task.default_config, tr.ALLOW: True, tr.RUNS: 3, tr.BUDGET: 0}
        with patch.object(tr, 'run_training', side_effect=tr.TrainingSkip('连续挑战须填写本轮总精力预算')):
            self.task.run()
        self.assertIn('总精力预算', self.info()['结果'])
        self.assertIn('总精力预算', self.info()[tr.ESTIMATE])


if __name__ == '__main__':
    unittest.main()
