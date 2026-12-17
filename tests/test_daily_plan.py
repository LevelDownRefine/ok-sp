from dataclasses import replace
import unittest

from src.daily_flow.daily_plan import Candidate, Snapshot, TIERS, plan_daily, plan_roam, verify_claim

CAPS = {'claim', 'gift', 'training'}
OPTIONS = dict(registered=CAPS, authorized=CAPS, enabled=CAPS)


class DailyPlanTests(unittest.TestCase):
    def test_roam_live_only_uses_actual_points_and_visible_rewards(self):
        ready = plan_roam(20, (('任务甲', 60), ('任务乙', 20)), (20,), ())
        self.assertEqual((ready.next_action, ready.deficit), ('row:任务甲', 80))
        self.assertEqual(plan_roam(60, (), (60, 40), (20,)).next_action, 'gift:60')
        self.assertEqual(plan_roam(60, (), (), (60, 40, 20)).deficit, 40)
        self.assertIsNone(plan_roam(60, (), (), (60, 40, 20)).next_action)
        self.assertIsNone(plan_roam(60, (), (60, 40), (20,), pending=True).next_action)
        self.assertIsNone(plan_roam(100, (), (100, 100), ()).next_action)
        self.assertIsNone(plan_roam(100, (), (60,), (60,)).next_action)
        self.assertEqual(plan_roam(160, (), (), tuple(TIERS)).deficit, 0)

    def test_one_click_two_rewards_does_not_use_stale_second_action(self):
        before = Snapshot('today', 100, (Candidate('a', 30, 'claim', claimable=True),
                                         Candidate('b', 30, 'claim', claimable=True)))
        after = replace(before, points=160, candidates=())
        self.assertEqual(plan_daily(before, **OPTIONS).next_action, 'a')
        self.assertTrue(verify_claim(before, after, 'a'))
        self.assertFalse(verify_claim(before, replace(after, points=130), 'a'))
        self.assertIsNone(plan_daily(after, **OPTIONS).next_action)

    def test_five_checked_never_retrigger_and_no_ready(self):
        v = Snapshot('today', 100, (Candidate('grind', 60, 'training'),), checked_gifts=TIERS)
        self.assertIsNone(plan_daily(v, **OPTIONS).next_action)
        self.assertIsNone(plan_daily(replace(v, ready_gifts=frozenset({20})), **OPTIONS).next_action)
        self.assertIsNone(plan_daily(Snapshot('today', 0), **OPTIONS).next_action)

    def test_claim_then_existing_gift_then_shortest(self):
        visible = Snapshot('today', 40, (Candidate('free', 5, 'claim', claimable=True),
                                        Candidate('short', 60, 'training'),
                                        Candidate('slow1', 30, 'training'),
                                        Candidate('slow2', 30, 'training')),
                           ready_gifts=frozenset({20}))
        self.assertEqual(plan_daily(visible, **OPTIONS).next_action, 'free')
        rest = replace(visible, candidates=visible.candidates[1:])
        self.assertEqual(plan_daily(rest, **OPTIONS).next_action, 'gift:20')
        done = replace(rest, ready_gifts=frozenset(), checked_gifts=frozenset({20}))
        self.assertTrue(verify_claim(rest, done, 'gift:20'))
        self.assertEqual(plan_daily(done, **OPTIONS).estimated_order, ('short',))
        self.assertIsNone(plan_daily(done, **{**OPTIONS, 'authorized': {'claim', 'gift'}}).next_action)

    def test_no_spending_by_default_and_separate_balances(self):
        v = Snapshot('today', 40, (Candidate('one', 30, 'training', (('energy', 10),)),
                                   Candidate('two', 30, 'training', (('energy', 10),))),
                     balances=(('energy', 19), ('coin', 100)))
        self.assertIsNone(plan_daily(v, **OPTIONS).next_action)
        self.assertIsNone(plan_daily(v, allow_spend=True, **OPTIONS).next_action)
        result = plan_daily(replace(v, balances=(('energy', 20),)), allow_spend=True, **OPTIONS)
        self.assertEqual(result.estimated_order, ('one', 'two'))

    def test_low_cost_route_prefers_free_then_budget_share(self):
        candidates = (Candidate('expensive', 40, 'training', (('energy', 20),)),
                      Candidate('coin', 40, 'training', (('coin', 100),)),
                      Candidate('free1', 20, 'training'),
                      Candidate('free2', 20, 'training'))
        view = Snapshot('today', 60, candidates, balances=(('energy', 100), ('coin', 1000)))
        free = plan_daily(view, allow_spend=True, **OPTIONS)
        self.assertEqual(free.estimated_order, ('free1', 'free2'))
        cheaper = plan_daily(replace(view, candidates=candidates[:2]), allow_spend=True, **OPTIONS)
        self.assertEqual(cheaper.estimated_order, ('coin',))

    def test_explicit_zero_cost_is_free_without_a_balance_read(self):
        free = Candidate('free', 20, 'training', (('energy', 0),))
        view = Snapshot('today', 80, (free,))
        for allow in (False, True):
            with self.subTest(allow=allow):
                self.assertEqual(plan_daily(view, allow_spend=allow, **OPTIONS).next_action, 'free')
        paid = replace(view, candidates=(replace(free, cost=(('energy', 0), ('coin', 2))),))
        self.assertIsNone(plan_daily(paid, allow_spend=True, **OPTIONS).next_action)
        funded = replace(paid, balances=(('coin', 2),))
        self.assertIsNone(plan_daily(funded, **OPTIONS).next_action)
        self.assertEqual(plan_daily(funded, allow_spend=True, **OPTIONS).next_action, 'free')
        for bad in ((('energy', -1),), (('energy', False),), (('', 0),)):
            invalid = replace(view, candidates=(replace(free, cost=bad),))
            self.assertEqual(plan_daily(invalid, **OPTIONS).reason, 'inconsistent_snapshot')
        ready = replace(view, candidates=(replace(free, capabilities='claim', claimable=True),))
        self.assertEqual(plan_daily(ready, **OPTIONS).reason, 'claim_ready')
        self.assertTrue(verify_claim(ready, replace(ready, points=100, candidates=()), 'free'))

    def test_does_not_advance_on_unknown_focus_return_or_reset(self):
        v = Snapshot('day-1', 100, (Candidate('a', 30, 'claim', claimable=True),))
        after = replace(v, points=130, candidates=())
        for conditions in ({'known': False}, {'foreground': False}, {'returnable': False}, {'day': 'day-2'}):
            self.assertFalse(verify_claim(v, replace(after, **conditions), 'a'))
        for conditions in ({'known': False}, {'foreground': False}, {'returnable': False}):
            self.assertIsNone(plan_daily(replace(v, **conditions), **OPTIONS).next_action)
        self.assertIsNone(plan_daily(v, pending=True, **OPTIONS).next_action)
