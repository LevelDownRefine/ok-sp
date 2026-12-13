"""人工构造的文字框，不含游戏图像，无法衡量 OCR 在游戏中的准确率。"""
import unittest
from pathlib import Path
from types import SimpleNamespace

from src.daily import ESTATE, ROAM, TRAIN, UNKNOWN, observe


def check(*items, size=(1920, 1080), hits=()):
    w, h = size
    boxes = [SimpleNamespace(name=s, x=round(x*w)-12, y=round(y*h)-6, width=24, height=12)
             for s, x, y in items]
    return observe(boxes, w, h, hits)


def card(x=.326, y=.175, ratio='1/1', label='领取'):
    return [('进度 ' + ratio, x-.04, y), ('足迹 +20', x, y+.176), (label, x, y+.255)]


TITLE = (ROAM, .08, .07)
LESSONS = [(TRAIN, .07, .07), ('日常筹备', .1, .22), ('重案回顾', .1, .55)]
LIMIT = '本日剩余收取奖励次数：'


class DailyTests(unittest.TestCase):
    def test_grid_across_sizes(self):
        for size in [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)]:
            with self.subTest(size=size):
                page = check(TITLE, *card(), *card(.486, ratio='0/150', label='前往'),
                             *card(.806, .52, '0/1', '进行中'), size=size)
                self.assertEqual(page.page, ROAM)
                self.assertEqual(page.details, ('1. 第1列 · 1/1 · 可领取', '2. 第2列 · 0/150 · 未完成',
                                                '3. 第4列 · 0/1 · 未完成'))

    def test_no_inference_after_reorder(self):
        before = check(TITLE, *card(), ('登录游戏', .326, .24))
        after = check(TITLE, *card(ratio='0/150', label='前往'), *card(.486, .52, label=''))
        self.assertIn('登录游戏 · 1/1 · 可领取', before.report())
        self.assertNotIn('登录游戏', after.report())
        self.assertNotIn('可领取', after.report())
        self.assertTrue(after.details[-1].endswith(UNKNOWN))

    def test_split_progress_and_fullwidth(self):
        page = check(TITLE, ('进度', .27, .17), ('１ ／ １', .32, .17), *card()[1:])
        self.assertIn('可领取', page.report())

    def test_no_cross_card(self):
        for wrong in [('领取', .486, .43), ('领取', .326, .78), ('领取', .12, .43)]:
            self.assertTrue(check(TITLE, *card()[:2], wrong).details[0].endswith(UNKNOWN))

    def test_conflicts(self):
        for ratio, label in [('0/1', '领取'), ('1/1', '前往'), ('1/1', '已领取'), ('1/1', '可领取收益')]:
            self.assertTrue(check(TITLE, *card(ratio=ratio, label=label)).details[0].endswith(UNKNOWN))
        self.assertTrue(check(TITLE, *card(), ('进行中', .33, .43)).details[0].endswith(UNKNOWN))

    def test_bad_ratio(self):
        for invalid in ['10/1', '1/0', '1/O', '-1/1', '1/1x', '']:
            self.assertEqual(check(TITLE, *card(ratio=invalid)).page, UNKNOWN)

    def test_missing_anchor(self):
        for words in [[], [TITLE], card(), [TITLE, card()[0], card()[2]], [('城中记事', .08, .07), *card()]]:
            self.assertEqual(check(*words).page, UNKNOWN)

    def test_template_title(self):
        page = check(*card(), hits={ROAM})
        self.assertEqual(page.source, '模板 + OCR')
        self.assertEqual(check(hits={ROAM}).page, UNKNOWN)
        self.assertEqual(check(TITLE, *card(), hits={TRAIN}).page, UNKNOWN)
        self.assertEqual(check(*card(), hits={ROAM, TRAIN}).page, UNKNOWN)

    def test_reject_occlusion_and_irregular_layout(self):
        self.assertEqual(check(TITLE, *card(), ('获得物品', .5, .24)).page, UNKNOWN)
        self.assertEqual(check(TITLE, *card(), size=(3440, 1440)).page, UNKNOWN)
        self.assertEqual(check(TITLE, *card(), *card(y=.225)).page, UNKNOWN)
        self.assertEqual(check(TITLE, *card(y=.79)).page, UNKNOWN)

    def test_remaining_is_not_completion(self):
        for tokens in [[(LIMIT + '1/1', .36, .15)], [(LIMIT, .31, .15), ('1/1', .44, .15)]]:
            page = check(*LESSONS, *tokens, ('240/240', .82, .045), *card())
            self.assertEqual(page.page, TRAIN)
            self.assertEqual(page.details, ('本日剩余收取奖励次数 1/1',))
            self.assertNotIn('可领取', page.report())

    def test_remaining_requires_context(self):
        self.assertEqual(check(LESSONS[0], (LIMIT+'1/1', .33, .15)).page, UNKNOWN)
        for tokens in [[('1/1', .39, .15)], [(LIMIT, .31, .15), ('1/1', .44, .8)],
                       [(LIMIT + '3/2', .36, .15)]]:
            self.assertTrue(check(*LESSONS, *tokens).details[0].endswith(UNKNOWN))

    def test_estate_countdown(self):
        estate = [(ESTATE, .08, .07), ('里程碑', .86, .3)]
        self.assertEqual(check(*estate, ('04:03后可领取收益', .18, .15)).details, ('收益仍在等待',))
        self.assertEqual(check(*estate, ('领取', .18, .2)).details, ('收益状态未知',))

    def test_native_template_folder_has_no_placeholder(self):
        assets = Path(__file__).resolve().parents[1] / 'assets/templates'
        self.assertFalse([p for p in assets.glob('*') if p.suffix != '.png'])
