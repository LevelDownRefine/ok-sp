"""No game captures. Exercise contradictory visible state using the normal PC reader."""
import unittest
from unittest.mock import patch

from src.daily_flow.modules import pc_ui
from src.daily_flow.modules.reward_ui import Snapshot, MAIL

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np is not None, 'NumPy required for 1920×1080 sample')
class RewardGuards(unittest.TestCase):
    def test_single_mail_still_enabled_blocks_all_done(self):
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        marks = {'mail_anchor', 'mail_footer', 'all_dim'}
        def find(_, features, spec, threshold):
            return (350, 983) if spec.name[8:] in marks else None
        with patch.object(pc_ui, 'unique_hit', find):
            self.assertEqual(pc_ui.read_pc(frame, None, None, 'mail'),
                             pc_ui.page(MAIL, payload=('all_done',)))
            marks.add('single_on')
            self.assertEqual(pc_ui.read_pc(frame, None, None, 'mail'), Snapshot())

    def test_tomorrow_on_ready_card_blocks_sign_in(self):
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        for opening, x, y, name in ((True, 624, 772, 'tomorrow'), (False, 1077, 490, 'cal_next')):
            def find(key, left, top, right, bottom, threshold):
                if key == name:
                    return conflict
                if key == 'gem':
                    return True
                first = left < x < right and top < y + (172 if opening else 86) < bottom
                return key.endswith('_ready' if first else '_wait')
            with patch.object(pc_ui, '_red', lambda f, i, j: (i, j) == (x+48, y-47)):
                conflict = False
                self.assertTrue(pc_ui._calendar(frame, find, opening))
                conflict = True
                self.assertFalse(pc_ui._calendar(frame, find, opening))
