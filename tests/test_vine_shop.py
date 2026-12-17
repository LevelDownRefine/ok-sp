"""桌边服务交易测试。只用模拟点击和独立临时记录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.daily_flow.journal import ActionJournal


class VineShopTest(unittest.TestCase):
    def setUp(self):
        from src.daily_flow.modules import vine_shop
        self.shop = vine_shop
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.journal = ActionJournal(Path(root.name)/'action.json', Path(root.name)/'estate.txt')
        self.task = SimpleNamespace(config={vine_shop.OPTION: True}, sleep=Mock())
        self.native = Mock()
        self.lease = SimpleNamespace(assert_valid=Mock())
        self.frame = SimpleNamespace(shape=(1080,1920,3))
        self.marks = {'vine_shop','vine_refresh','vine_next','vine_shop_ledger'}
        self.balance = 30
        self.price = ('3','购买')
        self.label = ('同心拉格','提升同族等级,+15传闻+3可信度')
        self.enterContext(patch.object(vine_shop, '_read', side_effect=self.ocr))

    def ocr(self, frame, task, x, y, r, b):
        if x == 331:
            return (str(self.balance),)
        if x == 821:
            return self.price
        if x == 589:
            return self.label
        return self.banner

    def hit(self, name, x, y, r, b, threshold=.9):
        if self.phase == 'banner':
            return None
        if name in self.marks:
            return (1,1)
        if self.phase == 'empty':
            return (692,623) if name=='vine_shop_empty' and (x,y)==(592,522) else None
        return {('vine_shop_flush',582,492):(740,542), ('vine_shop_cost3',786,672):(823,697),
                ('vine_shop_buy',851,672):(894,697)}.get((name,x,y))

    def run_shop(self, *events):
        stream = iter(events)
        def read():
            self.phase, value = next(stream, ('empty', 27))
            if self.phase=='banner':
                self.banner = value
            else:
                self.balance = value
            return self.frame, self.hit
        return self.shop.handle_shop(self.task,self.native,self.lease,self.journal,read,lambda:None)

    def test_verified_upgrade_single_submission(self):
        def click(key, point, guard):
            guard()
            self.assertTrue(self.journal.has_pending())
            self.assertEqual((key,point),('vine_upgrade',(894,697)))
        self.native.click_client.side_effect = click
        self.assertEqual(self.run_shop(('offer',30),('offer',30),('banner',('同族1级','50','6')),
                                      ('banner',('同族2级','65','9')),('empty',27),('empty',27)),
                         {'同族':(65,9)})
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())

    def test_unauthorized_low_clues_wrong_card_price_or_missing_ledger_skips(self):
        self.task.config.clear()
        self.assertEqual(self.run_shop(('offer',30),('offer',30)),{})
        self.task.config[self.shop.OPTION]=True
        self.assertEqual(self.run_shop(('offer',2),('offer',2)),{})
        self.assertEqual(self.run_shop(('offer',30),('offer',27)),{})
        self.price=('4','购买')
        self.assertEqual(self.run_shop(('offer',30),('offer',30)),{})
        self.price=('3','购买')
        self.label=('衰变','摧毁最多2张选定传闻')
        self.assertEqual(self.run_shop(('offer',30),('offer',30)),{})
        self.marks.remove('vine_shop_ledger')
        self.assertEqual(self.run_shop(('offer',30),('offer',30)),{})
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_unverified_first_slot_does_not_hide_a_verified_second_slot(self):
        self.phase = 'offer'

        def hit(name, x, y, r, b, threshold=.9):
            if (name, x, y) == ('vine_shop_flush', 582, 270):
                return (740, 320)  # 悬停时仅商品模板相似，未核对到购买与价格
            return self.hit(name, x, y, r, b, threshold)

        offer = self.shop._offer(self.frame, self.task, hit)
        self.assertEqual(offer.point, (894,697))
        self.assertEqual(offer.slot, (0,222))
        self.native.click_client.assert_not_called()

    def test_wrong_card_animation_blocks_retry(self):
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),('banner',('四家族2级','120','12')))
        self.assertTrue(self.journal.has_pending())
        with self.assertRaises(RuntimeError):
            self.run_shop(('offer',30),('offer',30))
        self.native.click_client.assert_called_once()

    def test_animation_without_expected_clue_delta_is_not_success(self):
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',27),('offer',27),('banner',('同族1级','50','6')),
                          ('banner',('同族2级','65','9')))
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    def test_old_level_two_alone_cannot_confirm_new_upgrade(self):
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),('banner',('同族2级','65','9')))
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()
