"""仅合成输入决策测试，无游戏素材，无系统按键。"""
import unittest
try:
    import cv2
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, '需要本地 OpenCV 和 NumPy')
class CoffeeTest(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.modules.coffee import Player
        self.player = Player()
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.frame[337:352, 1446:1471] = 220

    def step(self, *keys):
        def hit(name, x, y, r, b, threshold):
            if name.removeprefix('coffee_') in keys:
                return ((x+r)//2, (y+b)//2)
        return self.player.step(self.frame, None, hit)

    def test_marked_and_conflicting_drink(self):
        keys = ('beans', 'cups', 'wine', 'medium')
        self.assertEqual(self.step(*keys)['label'], '酒香型')
        self.frame[211:239, 1680:1708] = 245
        self.assertEqual(self.step(*keys)['label'], '中杯')
        self.frame[437:465, 1680:1708] = 245
        self.frame[974:1003, 1644:1721] = 220
        self.assertEqual(self.step(*keys, 'next')['label'], '下一步')
        self.assertEqual(self.step(*keys, 'fruit')['page'], 'unknown')
        self.frame[211:239, 1535:1563] = 245
        self.assertNotIn('click', self.step(*keys, 'next'))

    def test_unclear_ingredient_is_not_empty(self):
        keys = ('extras', 'syrup', 'wine', 'large')
        self.frame[253:276, 385:419] = 250
        self.assertNotIn('click', self.step(*keys))
        self.assertEqual(self.step(*keys, 'sugar', 'cream')['label'], '焦糖糖浆')
        self.assertNotIn('click', self.step(*keys, 'sugar', 'nut', 'cream'))

    def test_heat_only_once_and_no_click_on_popup(self):
        self.frame[899:909, 1661:1671] = 255
        self.assertEqual(self.step('heat', 'powder')['keys'], ('space',))
        self.assertNotIn('keys', self.step('heat', 'powder'))
        self.frame[390:724, 540:1290] = 245
        self.assertEqual(self.step('beans', 'cups', 'fruit'), {'page': 'unknown'})

    def test_result_no_consumption_or_unverified_next(self):
        for pair in [('skip', 'claim'), ('exit', 'paid')]:
            result = self.step('complete', 'stars', 'again', *pair)
            self.assertTrue(result['won'])
            self.assertIsNone(result['next'])
            self.assertIsNone(result['last'])
            self.assertNotIn('click', result)
            self.assertNotIn('keys', result)
        self.assertEqual(self.step('complete')['page'], 'transition')
        self.assertEqual(self.step('daily', 'active', 'start')['page'], 'unknown')
