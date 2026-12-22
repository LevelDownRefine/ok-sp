"""发布包须能在全新目录加载授权模板，保存截图不污染输入。"""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.config import build_config
from src.daily_flow.local_profile import load_local_profiles, PC
from tools.verify_release import approved_templates, verify_templates

ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(TestCase):
    def test_fresh_start_registers_all_tasks_even_if_templates_are_missing(self):
        from main import register_tasks
        activities = ['CoffeeTask', 'VineTask']
        manual = ['DailyUnifiedTask', 'CombatTask', 'TrainingTask', *activities, 'HotelTask']
        for flags, names in [({}, manual), ({'activities':True}, activities), ({'combat':True}, ['CombatTask'])]:
            config = build_config('test.exe')
            with patch.object(Path, 'glob', return_value=iter(())):
                register_tasks(config, **flags)
            self.assertEqual([name for _, name in config['onetime_tasks']], names)
            self.assertNotIn('GameEstateTask', str(config['onetime_tasks']))
            self.assertNotIn('RidingTask', str(config['onetime_tasks']))
        tools = build_config('test.exe', diagnostics=True)
        expected = list(tools['onetime_tasks'])
        for flags in ({}, {'activities': True}, {'combat': True}):
            register_tasks(tools, **flags)
            self.assertEqual(tools['onetime_tasks'], expected)
        # 重复注册不会追加重复项。
        config = build_config('test.exe')
        register_tasks(config)
        register_tasks(config)
        self.assertEqual([name for _, name in config['onetime_tasks']], manual)

    def test_task_names_on_the_page(self):
        import src.config
        MANUAL_TASKS = getattr(src.config, 'MANUAL_TASKS', ())
        self.assertEqual(len(MANUAL_TASKS), 6)
        self.assertEqual(len(set(MANUAL_TASKS)), 6)

    def test_retired_riding_shortcuts_do_not_start_other_tasks(self):
        from main import resolve_task_args
        for args, flags in [(['-t', '5'], {}), (['--task=05'], {}), (['-t5'], {}),
                            (['--task', 'RidingTask'], {}), (['-t', '皇家骑术竞技赛（测试）'], {}),
                            (['--activities', '-t', '3'], {'activities': True})]:
            with self.subTest(args=args), self.assertRaisesRegex(RuntimeError, '骑术任务已移除'):
                resolve_task_args(['main.py', *args], **flags)

    def test_retired_estate_entry_does_not_start_other_tasks(self):
        from main import resolve_task_args
        for args in (['-t', '2'], ['--task=02'], ['-t2'], ['-t', 'GameEstateTask'], ['-t', '自动地产收益领取'],
                     ['-t', 'src.tasks.AutoEstateTask.GameEstateTask'], ['--task', 'AutoEstateTask'],
                     ['-t', '自动地产收益领取（独立窗口）']):
            with self.subTest(args=args), self.assertRaisesRegex(RuntimeError, '独立地产入口已移除'):
                resolve_task_args(['main.py', *args])
        for flags in ({'combat': True}, {'activities': True}):  # 这两种模式的 2 号仍是原任务
            argv = ['main.py', '-t', '2']
            self.assertTrue(resolve_task_args(argv, **flags))
            self.assertEqual(argv, ['main.py', '-t', '2'])

    def test_legacy_task_numbers_keep_their_meaning(self):
        from main import resolve_task_args
        # v0.0.33 的默认列表：1 一键日常、2 地产、3 咖啡、4 红藤、5 骑术、6 战斗、7 历练、8 旅馆。
        for n, task in [(3, 'CoffeeTask'), (4, 'VineTask'), (6, 'CombatTask'), (7, 'TrainingTask'), (8, 'HotelTask')]:
            argv = ['main.py', '--child-session', '--task=' + str(n), '-e']
            self.assertTrue(resolve_task_args(argv))
            self.assertEqual(argv, ['main.py', '--child-session', '-e', '--task', task])
        for old, task in (('自动战斗（单场测试）', 'CombatTask'), ('自动历练（最高已解锁）', 'TrainingTask')):
            argv = ['main.py', '-t', old]
            self.assertTrue(resolve_task_args(argv))
            self.assertEqual(argv, ['main.py', '--task', task])
        for value in ('希尔伯特旅馆（实验）', 'HotelTask', 'src.tasks.TrainingTask.TrainingTask', '自动战斗', '9'):
            argv = ['main.py', '-t', value]
            self.assertTrue(resolve_task_args(argv))
            self.assertEqual(argv, ['main.py', '-t', value])
        for flags in ({}, {'combat': True}, {'activities': True}):
            argv = ['main.py', '-t', '1']
            self.assertTrue(resolve_task_args(argv, **flags))
            self.assertEqual(argv, ['main.py', '-t', '1'])
            self.assertFalse(resolve_task_args(['main.py'], **flags))
        for n in (1, 2):  # --activities 的编号不变
            argv = ['main.py', '-t', str(n)]
            self.assertTrue(resolve_task_args(argv, activities=True))
            self.assertEqual(argv, ['main.py', '-t', str(n)])

    def test_legacy_names_resolve_to_one_registered_task(self):
        # 用 OK 自己的匹配规则核对：旧编号和旧名换成的类名在新列表中唯一命中原任务。
        import main
        import src.config
        LEGACY_NAMES, LEGACY_NUMBERS = getattr(main, 'LEGACY_NAMES', {}), getattr(main, 'LEGACY_NUMBERS', {})
        self.assertTrue(LEGACY_NAMES and LEGACY_NUMBERS)
        MANUAL_TASKS = getattr(src.config, 'MANUAL_TASKS', ())
        classes = [name for _, name in MANUAL_TASKS]
        for name in (*LEGACY_NUMBERS.values(), *LEGACY_NAMES.values()):
            self.assertEqual(classes.count(name), 1)

    def test_approved_templates_present(self):
        folder = ROOT/'assets/templates'
        manifest = (ROOT/'assets/templates.sha256').read_bytes()
        approved = approved_templates(manifest)
        self.assertEqual({p.name for p in folder.iterdir() if p.is_file()}, set(approved))
        for filename, digest in approved.items():
            self.assertEqual(hashlib.sha256((folder/filename).read_bytes()).hexdigest(), digest)
        keys = {name.rsplit('_1920x1080_', 1)[0] for name in approved}
        for prefix in ('coffee','vine','ride','combat','training'):
            self.assertTrue(any(k.startswith('sp_auto_'+prefix+'_') for k in keys))

    def test_bundle_follows_manifest_and_rejects_missing_extra_or_changed_files(self):
        import json
        from io import BytesIO
        from zipfile import ZipFile

        def check(names, files, *, stale_update=False):
            def digest(data):
                return hashlib.sha256(data).hexdigest()

            manifest = ''.join(f'{digest(name.encode())}  {name}\n' for name in names).encode()
            managed = {'working/assets/templates/' + n: {'sha256': digest(n.encode())} for n in names}
            with ZipFile(BytesIO(), 'w') as bundle:
                bundle.writestr('working/assets/templates.sha256', manifest)
                bundle.writestr('pyappify-package.json', json.dumps({'files': {} if stale_update else managed}))
                for name, data in files.items():
                    bundle.writestr('working/assets/templates/' + name, data)
                with patch('tools.verify_release.TEMPLATE_MANIFEST', digest(manifest)):
                    verify_templates(bundle, '')

        a, b = 'sp_auto_a_1920x1080_1_1.png', 'sp_auto_b_1920x1080_2_2.png'
        files = {a: a.encode(), b: b.encode()}
        check([a], {a: a.encode()})
        check([a, b], files)
        alias = a.replace('_1_1', '_2_2')
        with self.assertRaisesRegex(ValueError, '模板识别名重复'):
            check([a, alias], {a: a.encode(), alias: alias.encode()})
        for names, supplied in [
            ([], {}), ([a, a], {a: a.encode()}),
            ([a, b], {a: a.encode()}), ([a], files), ([a, b], {**files, b: b'changed'}),
        ]:
            with self.subTest(names=names, files=list(supplied)), self.assertRaises(ValueError):
                check(names, supplied)
        with self.assertRaisesRegex(ValueError, '自动更新清单'):
            check([a, b], files, stale_update=True)
        with self.assertRaisesRegex(ValueError, '审核版本'):
            approved_templates(b'')

    def test_default_profile_without_personal_config(self):
        with TemporaryDirectory() as tmp:
            config = Path(tmp)/'missing.json'
            with patch('src.daily_flow.local_profile.DEFAULT_PROFILE_PATH', config):
                profiles = load_local_profiles()
                self.assertEqual(set(profiles), {'roam','mail','signin','detective'})
                self.assertTrue(all(p.execution_scope == PC for p in profiles.values()))
                self.assertEqual(load_local_profiles(config),{})
                config.write_text('{}',encoding='utf8')
                self.assertEqual(load_local_profiles(),{})

    def test_screenshot_identity_mask_does_not_change_recognition_frame(self):
        import numpy as np
        mask = build_config('test.exe')['screenshot_processor']
        for w,h,c in ((1920,1080,3),(1280,720,4),(2560,1440,3)):
            # 块状纹理的无留边画面。
            blocks = np.random.default_rng(w).integers(30,230,(18,32,c),dtype=np.uint8)
            frame = blocks[np.arange(h)*18//h][:,np.arange(w)*32//w]
            raw = frame.copy()
            visible = mask(frame)
            self.assertTrue(np.array_equal(frame,raw))
            self.assertTrue(np.array_equal(visible[:h//3], raw[:h//3]))
            self.assertTrue(np.all(visible[1055*h//1080,110*w//1920,:3]==0))
            self.assertTrue(np.array_equal(visible[h//2,w//2],frame[h//2,w//2]))
