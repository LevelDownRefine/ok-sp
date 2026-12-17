from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.launch_tasks import extend_entries, asset_report
from src.daily_flow.modules.pc_ui import templates


class LaunchTasksTests(TestCase):
    def test_base_and_diagnostics_keep_their_original_entries(self):
        for entries in ([], [['src.tasks.PreviewTask', 'PreviewTask']]):
            self.assertEqual(extend_entries(entries, combat=True), entries)

    def test_public_and_local_entries_match_the_preflight(self):
        base = [['src.tasks.AutoEstateTask', 'GameEstateTask']]
        with TemporaryDirectory() as tmp:
            assets = Path(tmp)
            self.assertEqual(extend_entries(base, folder=assets), base)
            self.assertIn('自动历练：缺少入口模板', asset_report(assets))
            (assets / 'sp_auto_training_level_1.png').touch()
            self.assertEqual(extend_entries(base, folder=assets), base)
            (assets / 'sp_auto_combat_clock_1.png').touch()
            (assets / 'sp_auto_ride_start.png').touch()
            self.assertEqual([name for _, name in extend_entries(base, folder=assets)],
                             ['GameEstateTask', 'RidingTask', 'CombatTask', 'TrainingTask'])
            self.assertIn('自动历练：检测到入口模板', asset_report(assets))
            names = templates('phase', required_only=True)
            for name in names[:-1]:
                (assets / f'{name}_1920x1080_322_41.png').touch()
            (assets / 'sp_auto_hud_tab_unrelated.png').touch()
            self.assertNotIn(['src.tasks.PhaseTask', 'PhaseTask'], extend_entries(base, folder=assets))
            self.assertIn('阶段计划领取（实验）：缺少入口模板', asset_report(assets))
            (assets / f'{names[-1]}.png').touch()
            self.assertEqual(extend_entries(base, folder=assets)[-1], ['src.tasks.PhaseTask', 'PhaseTask'])
            self.assertEqual([name for _, name in extend_entries(base, folder=assets, activities=True)],
                             ['CoffeeTask', 'VineTask', 'RidingTask'])
