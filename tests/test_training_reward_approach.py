"""历练战后近点对齐：跨过目标、交回转向、单帧提示与同场预算（合成轨迹，无游戏账号）。

F 只代表按键意图，到达提示与实际到账不在此验证。
"""
import unittest
from unittest.mock import patch

try:
    from src.daily_flow.modules import training_run as tr
    from tests import training_approach_sim as sim
except ModuleNotFoundError as exc:
    if exc.name != 'numpy':
        raise
    tr = None


@unittest.skipIf(tr is None, '需要 NumPy')
class RewardApproachTrajectoryTest(unittest.TestCase):
    def named(self, name):
        return next(t for t in sim.trajectories(tr) if t.name == name)

    def run_named(self, name):
        return sim.run(tr, self.named(name))

    def mirrored(self, stem):
        return [(label, self.run_named(f'{stem}（{label}）')) for label in ('右', '左')]

    def assertSafe(self, r):
        self.assertEqual(r['wrong'], 0, r['inputs'])
        self.assertFalse(r['pending'])
        self.assertLessEqual(r['f'], 1)

    def assertReached(self, r):
        self.assertSafe(r)
        self.assertIsNone(r['error'], r['inputs'])
        self.assertEqual(r['f'], 1)
        self.assertEqual(r['inputs'][-1], 'f')

    def test_front_and_offset_approach_reach_prompt(self):
        self.assertReached(self.run_named('正前方直行'))
        for label, r in self.mirrored('偏前方横移后直行'):
            with self.subTest(side=label):
                self.assertReached(r)

    def test_stable_turn_hint_in_near_flow_is_handed_back_instead_of_waiting(self):
        # 原实现：近点里连续出现小转/屏边提示时原地等 5 秒后报错。
        for stem in ('近处偏前方，提示变成小转', '前进跨过目标后屏边提示', '距离读数缺失'):
            for label, r in self.mirrored(stem):
                with self.subTest(stem=stem, side=label):
                    self.assertReached(r)
                    self.assertGreaterEqual(r['turns'], 1)
                    self.assertLess(r['seconds'], 15)

    def test_strafe_crossing_uses_half_step_instead_of_repeating_full_strafes(self):
        # 原实现：同幅度 A/D 交替 9 次后达到 28 秒阶段时限。
        for label, r in self.mirrored('横移跨过目标'):
            with self.subTest(side=label):
                self.assertReached(r)
                self.assertLessEqual(r['reversals'], 2)
                self.assertTrue(any(k.endswith('/2') for k in r['inputs']))

    def test_growing_offset_or_no_progress_stops_the_same_direction(self):
        for stem, cause in (('横移后偏差增长', '偏差由'), ('横移无进展', '无进展')):
            for label, r in self.mirrored(stem):
                with self.subTest(stem=stem, side=label):
                    self.assertSafe(r)
                    self.assertEqual(r['f'], 0)
                    self.assertIn(cause, r['error'])
                    self.assertIn('停止重复原方向', r['error'])
                    key = 'd' if label == '右' else 'a'
                    limit = 1 if stem == '横移后偏差增长' else tr.NEAR_STALL_CAP
                    self.assertEqual(r['inputs'], [key]*limit)

    def test_occlusion_competing_and_relocated_marker_never_authorize_movement(self):
        for stem in ('长时间遮挡', '竞争目标', '旧坐标后重现他处'):
            for label, r in self.mirrored(stem):
                with self.subTest(stem=stem, side=label):
                    self.assertSafe(r)
                    self.assertEqual(r['f'], 0)
                    self.assertIn('未重获同一领奖标记', r['error'])
                    self.assertEqual(r['moves'], 2)  # 扰动出现前已确认的两步
        for label, r in self.mirrored('短暂遮挡后同一目标'):
            with self.subTest(side=label):
                self.assertReached(r)

    def test_distance_jump_is_not_near_or_crossing_evidence(self):
        for stem in ('距离跳变一帧', '距离持续跳变'):
            for label, _ in self.mirrored(stem):
                with self.subTest(stem=stem, side=label):
                    traj = self.named(f'{stem}（{label}）')
                    with patch.object(sim, 'Mock') as info:
                        r = sim.run(tr, traj)
                    self.assertReached(r)
                    if stem == '距离持续跳变':
                        texts = ' '.join(str(c) for c in info.return_value.call_args_list)
                        self.assertIn('距离读数跳变', texts)

    def test_single_frame_prompt_interrupts_without_f(self):
        # 闪现帧为注入帧：若据此按 F 或紧接着移动，误输入计数会增加。
        for label in ('右', '左'):
            with self.subTest(side=label):
                with patch.object(sim, 'Mock') as info:
                    r = sim.run(tr, self.named(f'单帧交互提示（{label}）'))
                self.assertReached(r)  # 唯一一次 F 发生在真实连续提示之后
                texts = ' '.join(str(c) for c in info.return_value.call_args_list)
                self.assertIn('交互提示仅一帧', texts)

    def test_prompt_vanishing_before_f_cancels_without_claim(self):
        for label, r in self.mirrored('F 前提示消失'):
            with self.subTest(side=label):
                self.assertSafe(r)
                self.assertTrue(r['arrived'])        # 到达提示出现过
                self.assertEqual(r['f'], 0)          # 但没有发送 F
                self.assertIn('未发送', r['error'])

    def test_f10_stops_without_further_input(self):
        for label, r in self.mirrored('F10 紧急停止'):
            with self.subTest(side=label):
                self.assertSafe(r)
                self.assertIn('F10', r['error'])
                self.assertEqual(r['moves'], 2)
                self.assertEqual(r['f'], 0)

    def test_reentry_shares_one_budget_per_battle_and_next_battle_starts_fresh(self):
        made = {'near': [], 'search': []}
        near_cls, search_cls = tr.NearBudget, tr.SearchBudget

        def near(*a, **k):
            made['near'].append(near_cls(*a, **k))
            return made['near'][-1]

        def search(*a, **k):
            made['search'].append(search_cls(*a, **k))
            return made['search'][-1]
        traj = '距离读数缺失（右）'  # 无距离读数，整场停留在「开始对齐」，左右次数不会因换阶段清零
        with patch.object(tr, 'NearBudget', side_effect=near), \
                patch.object(tr, 'SearchBudget', side_effect=search):
            first = sim.run(tr, self.named(traj))
            second = sim.run(tr, self.named(traj))
        self.assertEqual((len(made['near']), len(made['search'])), (2, 2))
        for r, budget, aimed in zip((first, second), made['near'], made['search']):
            self.assertReached(r)
            self.assertGreaterEqual(budget.entries, 2)
            self.assertGreaterEqual(budget.handoffs, 1)
            self.assertEqual(budget.stage, '开始对齐')
            lateral = sum(k[0] in 'ad' and not k.startswith(('left', 'right')) for k in r['inputs'])
            self.assertEqual(budget.steps['a']+budget.steps['d'], lateral)
            self.assertEqual(aimed.aimed, r['turns'])
        self.assertEqual(first['inputs'], second['inputs'])  # 下一场不继承上一场的锚点或计数

    def test_handoff_cap_bounds_repeated_reentry(self):
        self.assertGreaterEqual(tr.NEAR_HANDOFF_CAP, 1)
        budget = tr.NearBudget(handoffs=tr.NEAR_HANDOFF_CAP)
        with patch.object(tr, 'NearBudget', return_value=budget):
            r = sim.run(tr, self.named('近处偏前方，提示变成小转（右）'))
        self.assertSafe(r)
        self.assertEqual(r['f'], 0)
        self.assertIn('已交回转向', r['error'])
        self.assertEqual(r['turns'], 0)


if __name__ == '__main__':
    unittest.main()
