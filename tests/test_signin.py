import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily import DONE, READY, UNKNOWN, Word, observe
from src.signin import OPENING_CELLS, SignInCheck, inspect_signin


def english(claims=(1,)):
    return [Word('CityEvents', .08, .064), Word('OpeningSignIn', .10, .30),
            Word('OpeningSignIn', .92, .18)] + [
        w for day, x in enumerate(OPENING_CELLS, 1)
        for w in [Word(f'Day{day:02}', x, .563),
                  Word('Claim' if day in claims else 'SignIn', x, .875)]
    ]


def chinese():
    return [Word('城中活动', .08, .07), Word('开幕签到', .1, .3),
            Word('十四日推演', .1, .35), Word('开幕签到', .88, .19),
            Word('第1天', .34, .55), Word('第2天', .46, .55)]


def box(word, width=1920, height=1080):
    return SimpleNamespace(name=word.text, x=word.x*width-1, y=word.y*height-1, width=2, height=2)


class SignInTest(unittest.TestCase):
    def test_public_layout_through_main_parser_and_confirmation(self):
        reading = observe(list(map(box, english())), 1920, 1080)
        self.assertEqual((reading.page, reading.items[0].value, reading.items[0].state),
                         ('开幕签到', '第1天', READY))
        self.assertIn('不推断日期', reading.items[0].evidence)
        check = SignInCheck()
        self.assertEqual(check.add(reading).items[0].state, UNKNOWN)
        self.assertEqual(check.add(reading).items[0].state, READY)

    def test_non_widescreen_signin_does_not_affect_mail(self):
        for width, height in ((1280, 1024), (1080, 1920)):
            with self.subTest(width=width, height=height):
                reading = observe([box(w, width, height) for w in english()], width, height)
                self.assertEqual(reading.page, UNKNOWN)
                mail = [Word('邮件', .08, .10), Word('附件', .55, .55)]
                self.assertEqual(observe([box(w, width, height) for w in mail], width, height).page, '邮件')

    def test_english_side_label_alone_cannot_identify_page(self):
        words = [w for w in english() if not (w.text == 'OpeningSignIn' and w.x > .7)]
        self.assertEqual(inspect_signin(words, ()).page, UNKNOWN)

    def test_missing_or_swapped_labels_cannot_classify(self):
        self.assertEqual(inspect_signin(english()[:-2], ()).page, UNKNOWN)
        words = [Word('Day02', w.x, w.y) if w.text == 'Day01' else w for w in english()]
        self.assertEqual(inspect_signin(words, ()).page, UNKNOWN)

    def test_lock_label_multiple_claims_and_surplus_claim_fail_closed(self):
        for words in (english(()), english((1, 2)), [*english(), Word('Claim', .7, .86)]):
            with self.subTest(words=words):
                self.assertEqual(inspect_signin(words, ()).items[0].state, UNKNOWN)

    def test_unassigned_or_off_row_cta_not_ready(self):
        for x, y in [(.373, .875), (.325, .75)]:
            words = [Word('Claim', x, y) if w.text == 'Claim' else w for w in english()]
            self.assertEqual(inspect_signin(words, ()).items[0].state, UNKNOWN)

    def test_similar_non_signin_layout_and_duplicate_title_rejected(self):
        local = (Word('sp_sign_today', .34, .58), Word('sp_reward_ready', .34, .60))
        for position in [(.42, .23), (.8, .31), (.1, .10)]:
            words = [w for w in chinese() if not (w.text == '开幕签到' and w.x > .24)]
            words += [Word('开幕签到', *position), Word('活动说明', .66, .21)]
            self.assertEqual(inspect_signin(words, local).page, UNKNOWN)
        self.assertEqual(inspect_signin([*chinese(), Word('开幕签到', .90, .20)], local).page, UNKNOWN)

    def test_chinese_signed_requires_local_same_cell_template(self):
        words = chinese()
        mark = [Word('sp_sign_today', .34, .59), Word('sp_reward_done', .345, .60)]
        reading = inspect_signin(words, mark)
        self.assertEqual((reading.items[0].value, reading.items[0].state), ('第1天', DONE))
        self.assertEqual(inspect_signin(words, ()).items[0].state, UNKNOWN)

    def test_neighbor_and_ambiguous_template_do_not_borrow_state(self):
        today = Word('sp_sign_today', .34, .59)
        for marks in (
            (today, Word('sp_reward_ready', .447, .59)),
            (today, Word('sp_reward_ready', .400, .59)),
            (today, Word('sp_reward_ready', .34, .60), Word('sp_reward_done', .345, .60)),
            (today, today, Word('sp_reward_ready', .34, .60)),
        ):
            with self.subTest(marks=marks):
                reading = inspect_signin(chinese(), marks)
                check = SignInCheck()
                self.assertEqual(check.add(reading).items[0].state, UNKNOWN)
                self.assertEqual(check.add(reading).items[0].state, UNKNOWN)

    def test_manual_ok_task_through_run_entry(self):
        import src
        ready = inspect_signin(english(), ())
        emitted = Mock()

        class Base:
            def __init__(self):
                self.default_config = {}
                self.config_type = {}
                self.config = {'最低置信度（%）': 70}
                self.executor = SimpleNamespace(feature_set=None)
                self.next_frame = Mock(side_effect=[SimpleNamespace(size=1), SimpleNamespace(size=1)])
                self.sleep = Mock()
                self.info_set = Mock()
                self.ocr = Mock()

        ok = ModuleType('ok')
        ok.BaseTask = Base
        ok.og = SimpleNamespace(my_app=SimpleNamespace(ready=SimpleNamespace(emit=emitted)))
        kit = ModuleType('ok.ui.qt.kit')
        kit.icon = lambda name: name
        reader = ModuleType('src.read_daily')
        reader.analyze = Mock(side_effect=lambda frame, features, read: (ready, read(frame), ()))
        with patch.dict(sys.modules, {'ok': ok, 'ok.ui.qt.kit': kit, 'src.read_daily': reader}):
            spec = importlib.util.spec_from_file_location('signin_task_test', Path(src.__file__).parent /
                                                         'tasks' / 'SignInTask.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            task = module.SignInTask()
            task.run()
            self.assertEqual(emitted.call_args.args[1].items[0].state, READY)
            emitted.reset_mock()
            again = SimpleNamespace(size=1)
            repeated = module.SignInTask()
            repeated.next_frame = Mock(return_value=again)
            repeated.run()
            self.assertEqual(repeated.ocr.call_count, 1)
            self.assertEqual(emitted.call_args.args[1].page, UNKNOWN)
        self.assertEqual(task.next_frame.call_count, 2)
        self.assertEqual(task.ocr.call_count, 2)

    def test_switch_or_overlay_invalidates_previous(self):
        check = SignInCheck()
        ready = inspect_signin(english(), ())
        second = inspect_signin(english((2,)), ())
        self.assertEqual(check.add(ready).items[0].state, UNKNOWN)
        self.assertEqual(check.add(second).items[0].state, UNKNOWN)
        self.assertEqual(check.add(second).items[0].state, READY)
        covered = inspect_signin([*english(), Word('获得物品', .5, .33)], ())
        self.assertEqual(check.add(covered).page, UNKNOWN)
        self.assertEqual(check.add(covered).page, UNKNOWN)
        # 通用奖励层也可遮住中文标记；不能继承之前状态。
        flags = (Word('sp_sign_today', .34, .58), Word('sp_reward_ready', .34, .6))
        cn = [*chinese(), Word('已获得', .5, .33)]
        self.assertEqual(inspect_signin(cn, flags).page, UNKNOWN)
        self.assertEqual(check.add(second).items[0].state, UNKNOWN)


if __name__ == '__main__':
    unittest.main()
