import unittest

from src.daily import DONE, ESTATE, READY, ROAM, TODO, TRAIN, UNKNOWN, Word
from tests.test_daily import check


class ReleaseTests(unittest.TestCase):
    def test_income_panel(self):
        page = [(ESTATE, .08, .07), ('里程碑', .1, .28)]
        for fields, expected in [
            (['当前可领取207,822', '+183/分钟'], READY),
            (['当前可领取207,822', '+18,3/分钟'], UNKNOWN),
            (['当前可领取207,822', '0/分钟'], UNKNOWN),
            (['当前可领取', '00', '+183/分钟'], UNKNOWN),
            (['当前可领取', '2,82', '+183/分钟'], UNKNOWN),
            (['当前可领取', '10', '22', '+183/分钟'], UNKNOWN),
            (['01:04:12后可领取收益', '102'], TODO),
        ]:
            words = [(s, .06+.055*i, .16) for i, s in enumerate(fields)]
            with self.subTest(fields=fields):
                self.assertEqual(check(*page, *words).items[0].state, expected)
        external = [('当前可领取', .88, .18), ('200', .2, .16)]
        self.assertEqual(check(*page, *external, marks=[Word('sp_income_ready', .1, .17)]).items[0].state, UNKNOWN)

    def test_launch_list_and_descending_tiers(self):
        tiers = [(str(v), .22, .32+.08*i) for i, v in enumerate((100, 80, 60, 40, 20))]
        words = [(ROAM, .08, .07), ('120', .205, .75), *tiers,
                 ('累计消耗150点精力', .36, .31), ('进度90/150', .335, .375),
                 ('+60', .705, .34), ('前往', .81, .34),
                 ('登录游戏', .33, .47), ('进度', .31, .53), ('1/1', .37, .53),
                 ('+20', .70, .49)]
        icons = [Word('sp_gift_done', .18, .32), Word('sp_claimed', .81, .495)]
        result = check(*words, marks=icons)
        self.assertEqual([r.state for r in result.items], [TODO, DONE, DONE]+[UNKNOWN]*4)
        self.assertEqual(result.items[0].value, '90/150 · 足迹 +60')
        self.assertEqual(result.items[2].value, '足迹合计 120')
        self.assertEqual(check(*words, ('领取', .82, .49)).items[1].state, READY)
        self.assertEqual(check(*words, ('领取', .82, .49), marks=icons).items[1].state, UNKNOWN)
        self.assertEqual(check(*words).items[1].state, UNKNOWN)
        self.assertEqual(check(*words, ('已获得', .5, .2)).page, UNKNOWN)

    def test_sign_and_mail_are_scoped(self):
        for title, anchor in [('十四日推演', 'sp_sign_today'), ('开幕签到', 'sp_sign_today'),
                              ('邮件', 'sp_mail_asset')]:
            title_x = .08 if title == '邮件' else .8  # 签到要求活动正文标题，非左侧菜单。
            title_y = .08 if title == '邮件' else .18
            tokens = [(title, title_x, title_y), ('第1天', .25, .42), ('第2天', .5, .42), ('一键领取', .85, .9)]
            self.assertEqual(check(*tokens).items[0].state, UNKNOWN)
            marks = [Word(anchor, .25, .44), Word('sp_reward_ready', .25, .53),
                     Word('sp_reward_done', .5, .53)]
            self.assertEqual(check(*tokens, marks=marks).items[0].state, READY)
            marks.append(Word('sp_reward_done', .26, .5))
            self.assertEqual(check(*tokens, marks=marks).items[0].state, UNKNOWN)
        self.assertEqual(check(('登录游戏', .2, .3), ('领取', .3, .4)).page, UNKNOWN)

    def test_result_needs_both_templates(self):
        marks = [Word('sp_result', .5, .1), Word('sp_result_reward', .5, .7)]
        self.assertEqual(check(marks=marks[:1]).page, UNKNOWN)
        self.assertEqual(check(marks=marks).page, '历练结算')
        self.assertEqual(check(marks=marks).items[0].state, UNKNOWN)

    def test_round_rejects_transitions_and_replaces_changed_page(self):
        from src.rounds import DailyRound
        from src.daily import Item, Observation
        session = DailyRound()
        ready = Observation(ESTATE, (Item('地产收益', '400', '可领', READY),))
        wait = Observation(ESTATE, (Item('地产收益', '0', '等待', TODO),))
        roam = Observation(ROAM, (Item('登录游戏', '1/1', '领取', READY),))
        for page in (ready, Observation(), ready):
            session.add(page)
        self.assertEqual(session.summary().page, UNKNOWN)
        for page in (ready, roam, roam):
            session.add(page)
        self.assertEqual(len(session.summary().items), 2)
        session.add(wait)
        self.assertNotIn(ESTATE, session.pages)
        session.add(wait)
        self.assertEqual([r.state for r in session.summary().items], [TODO, READY])
        self.assertEqual(DailyRound().summary().page, UNKNOWN)

    def test_decreasing_timer_is_still_cooling(self):
        from src.rounds import DailyRound
        session = DailyRound()
        for sec in ('59', '58'):
            session.add(check((ESTATE, .08, .07), ('里程碑', .1, .28),
                              (f'04:{sec}后可领取收益', .12, .16)))
        self.assertEqual(session.summary().items[0].evidence, '等待 04:58')
