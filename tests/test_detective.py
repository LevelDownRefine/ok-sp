from unittest import TestCase
from src.daily_flow.modules.detective import TRACK, TASKS, verified
from src.daily_flow.modules.pc_ui import page
from src.daily_flow.modules.reward_ui import Target


def snap(kind, state, level, xp, weekly):
    ready = state == 'ready'
    targets = (Target(kind + '_claim', (1404, 989)),) if ready else ()
    return page(kind, targets, (state, level, xp, weekly, ready and kind == TRACK, ready and kind == TASKS))


class DetectiveTests(TestCase):
    def test_weekly_receipt_requires_same_page_and_exact_growth(self):
        before = snap(TASKS, 'ready', 15, 400, 6400)
        self.assertTrue(verified(before, snap(TASKS, 'done', 16, 200, 7200)))
        self.assertTrue(verified(before, snap(TASKS, 'done', 15, 700, 6700)))
        for after in (snap(TRACK, 'ready', 16, 200, 7200), snap(TASKS, 'done', 15, 400, 6400),
                      snap(TASKS, 'done', 16, 200, 7100), snap(TASKS, 'ready', 16, 200, 7200),
                      snap(TASKS, 'unknown', 16, 200, 7200), snap(TASKS, 'done', 14, 400, 5400)):
            self.assertFalse(verified(before, after))

    def test_track_receipt_requires_unchanged_level_and_experience(self):
        before = snap(TRACK, 'ready', 16, 200, 7200)
        self.assertTrue(verified(before, snap(TRACK, 'done', 16, 200, 7200)))
        for after in (snap(TRACK, 'done', 15, 400, 6400), snap(TASKS, 'done', 16, 200, 7200),
                      snap(TRACK, 'unknown', 16, 200, 7200), snap(TRACK, 'ready', 16, 200, 7200)):
            self.assertFalse(verified(before, after))
