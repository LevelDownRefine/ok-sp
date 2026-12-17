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
        self.task = SimpleNamespace(config={vine_shop.OPTION: True}, sleep=Mock(),
                                    ocr=Mock(return_value=[]), info_set=Mock())
        self.native = Mock()
        self.lease = SimpleNamespace(assert_valid=Mock())
        self.frame = SimpleNamespace(shape=(1080,1920,3))
        self.marks = {'vine_shop','vine_refresh','vine_next','vine_shop_ledger'}
        self.balance = 30
        self.price = ('3','购买')
        self.label = ('同心拉格','提升同族等级,+15传闻+3可信度')
        self.refusal = ''
        self.static_refusal = ''
        self.enterContext(patch.object(vine_shop, '_read', side_effect=self.ocr))
        self.extra_offers = self.enterContext(patch.object(vine_shop, '_extra_offers', return_value=()))
        self.owned_count = self.enterContext(patch.object(vine_shop, '_owned_count', return_value=None))
        self.full_notice = self.enterContext(patch.object(vine_shop, '_full_notice', return_value=False))

    def ocr(self, frame, task, x, y, r, b):
        if x == 331:
            return (str(self.balance),)
        if x == 821:
            return self.price
        if x == 589:
            return self.label
        return self.banner

    def hit(self, name, x, y, r, b, threshold=.9):
        if name == 'vine_notice':
            return (960,410) if self.phase == 'notice' else None
        if self.phase == 'banner':
            return None
        if name in self.marks:
            return (1,1)
        if self.phase == 'empty':
            return (x+100,623) if name=='vine_shop_empty' and (x,y) in ((592,522),(1132,522)) else None
        return {('vine_shop_flush',582,492):(740,542), ('vine_shop_cost3',786,672):(823,697),
                ('vine_shop_buy',851,672):(894,697)}.get((name,x,y))

    def run_shop(self, *events):
        stream = iter(events)
        def read():
            self.phase, value = next(stream, ('empty', 27))
            self.task.ocr.return_value = ([SimpleNamespace(name=self.refusal)]
                                          if self.phase in ('notice','toast') else [])
            if self.static_refusal:
                self.task.ocr.return_value.append(SimpleNamespace(name=self.static_refusal))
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

    def test_refused_cap_waits_for_same_shop_without_debit_and_skips(self):
        # 通用文案合成测试，不代表已从实机确认提示原文。
        self.refusal = '购买次数已达上限，无法购买'
        self.assertEqual(self.run_shop(('offer',30),('offer',30),('notice',30),
                                       ('offer',30),('offer',30)), {})
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())
        self.task.info_set.assert_called_once()

    def test_refusal_with_debit_or_missing_return_keeps_pending(self):
        self.refusal = '无法购买'
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),('notice',27),
                          ('offer',30),('offer',30))
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    def test_cap_toast_without_notice_template_must_disappear(self):
        self.refusal = '无法购买'
        self.assertEqual(self.run_shop(('offer',30),('offer',30),('toast',30),
                                       ('toast',30),('offer',30),('offer',30)), {})
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())

    def test_persistent_refusal_dialog_is_not_blindly_dismissed(self):
        self.refusal = '等级已满'
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),*([('notice',30)]*60))
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    def test_unchanged_balance_without_explicit_refusal_is_not_receipt(self):
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),*([('offer',30)]*60))
        self.assertTrue(self.journal.has_pending())

    def test_preexisting_refusal_text_is_not_new_purchase_receipt(self):
        self.static_refusal = '无法购买'
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',30),('offer',30),*([('offer',30)]*60))
        self.assertTrue(self.journal.has_pending())
        self.native.click_client.assert_called_once()

    def test_new_refusal_is_distinct_from_static_other_product_text(self):
        self.static_refusal = '无法购买'
        self.refusal = '购买次数已达上限'
        self.assertEqual(self.run_shop(('offer',30),('offer',30),('notice',30),
                                       ('offer',30),('offer',30)), {})
        self.assertFalse(self.journal.has_pending())

    def test_missing_ocr_name_is_ignored(self):
        self.task.ocr.return_value = [SimpleNamespace(name=None), SimpleNamespace(), None]
        self.assertEqual(self.shop._refusal(self.frame,self.task), '')

    def test_generic_prompt_or_question_is_not_refusal(self):
        for text in ('提示', '购买成功', '是否确认购买？', '是否无法购买', '等级尚未达到上限'):
            self.task.ocr.return_value = [SimpleNamespace(name=text)]
            self.assertEqual(self.shop._refusal(self.frame,self.task), '', text)

    def test_same_offer_can_be_bought_twice_with_each_debit_verified(self):
        self.assertEqual(self.run_shop(
            ('offer',6),('offer',6),('banner',('同族1级','50','6')),
            ('banner',('同族2级','65','9')),('offer',3),('offer',3),
            ('offer',3),('offer',3),('banner',('同族2级','65','9')),
            ('banner',('同族3级','80','12')),('empty',0),('empty',0)), {'同族':(80,12)})
        self.assertEqual(self.native.click_client.call_count, 2)
        self.assertFalse(self.journal.has_pending())

    def test_second_purchase_with_unverified_debit_keeps_pending(self):
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',6),('offer',6),('banner',('同族1级','50','6')),
                          ('banner',('同族2级','65','9')),('offer',3),('offer',3),
                          ('offer',3),('offer',3),('banner',('同族2级','65','9')),
                          ('banner',('同族3级','80','12')),('empty',1),('empty',1))
        self.assertEqual(self.native.click_client.call_count, 2)
        self.assertTrue(self.journal.has_pending())

    def test_cap_skips_only_that_product_then_upgrades_other_offer(self):
        def extra(frame, task, hit, clues, **kwargs):
            if self.phase == 'empty':
                return ()
            return (self.shop.Offer('三方',(20,2),clues,(540,222),(1434,697)),)
        self.extra_offers.side_effect = extra
        self.refusal = '无法购买'
        self.assertEqual(self.run_shop(
            ('offer',3),('offer',3),('notice',3),('offer',3),('offer',3),
            ('offer',3),('offer',3),('banner',('三方1级','30','3')),
            ('banner',('三方2级','50','5')),('empty',0),('empty',0)), {'三方':(50,5)})
        self.assertEqual(self.native.click_client.call_count, 2)
        self.assertFalse(self.journal.has_pending())

    def test_one_clue_can_buy_one_point_inventory_good(self):
        self.extra_offers.side_effect = lambda frame,task,hit,clues,**kw: (
            () if self.phase=='empty' else
            (self.shop.Offer('献礼',(0,0),clues,(0,222),(894,697),
                             price=1, category='red', owned=1),))
        self.owned_count.return_value = 2
        self.assertEqual(self.run_shop(('offer',1),('offer',1),('empty',0),('empty',0)), {})
        self.native.click_client.assert_called_once()
        self.assertFalse(self.journal.has_pending())

    def test_inventory_purchase_requires_count_increment(self):
        self.extra_offers.side_effect = lambda frame,task,hit,clues,**kw: (
            () if self.phase=='empty' else
            (self.shop.Offer('献礼',(0,0),clues,(0,222),(894,697),
                             price=1, category='red', owned=1),))
        self.owned_count.return_value = 1
        with self.assertRaisesRegex(RuntimeError, '不重试'):
            self.run_shop(('offer',1),('offer',1),*([('empty',0)]*60))
        self.native.click_client.assert_called_once()
        self.assertTrue(self.journal.has_pending())

    def test_already_full_inventory_notice_skips_before_click(self):
        self.extra_offers.side_effect = lambda frame,task,hit,clues,**kw: (
            self.shop.Offer('献礼',(0,0),clues,(0,222),(894,697),
                             price=1, category='red', owned=1),)
        self.full_notice.return_value = True
        self.assertEqual(self.run_shop(('offer',1),('offer',1)), {})
        self.native.click_client.assert_not_called()
        self.assertFalse(self.journal.has_pending())

    def test_privilege_sets_nine_only_after_verified_inventory_receipt(self):
        self.price = ('4','购买')
        self.extra_offers.side_effect = lambda frame,task,hit,clues,**kw: (
            () if self.phase=='empty' else
            (self.shop.Offer('特权',(0,0),clues,(0,222),(894,697),
                             price=7, category='white', owned=3, effect='hand_limit'),))
        self.owned_count.return_value = 4
        self.task.vine_hand_count = 8
        self.assertEqual(self.run_shop(('offer',7),('offer',7),('empty',0),('empty',0)), {})
        self.native.click_client.assert_called_once()
        self.assertEqual(self.task.vine_hand_count, 9)
        self.assertFalse(self.journal.has_pending())
