"""左栏状态测试，不把首通提示或固定难度编号当成通关回执。"""
import unittest
import numpy as np

from src.daily_flow.modules.vine_progress import ROWS, next_stage_ready, next_stage_selection, stage_evidence


class VineProgressTests(unittest.TestCase):
    def image(self, selected, *, completed=None, locked=None):
        frame = np.zeros((1080,1920,3), np.uint8)
        completed = range(selected) if completed is None else completed
        locked = range(selected+1,len(ROWS)) if locked is None else locked
        for i in completed:
            y = ROWS[i]
            frame[y-10:y+10,90:110] = (60,190,140)
        for i in locked:
            y = ROWS[i]
            frame[y-7:y+7,95:109] = (165,180,185)
        y = ROWS[selected]
        frame[y-43:y-40,70:250] = (95,180,205)
        frame[y+37:y+41,70:250] = (95,180,205)
        return frame

    def test_previous_completed_selection_can_click_only_verified_next_row(self):
        frame=self.image(1)
        y=ROWS[1]
        frame[y-45:y-35,70:250]=0
        frame[y+35:y+45,70:250]=0
        y=ROWS[0]
        frame[y-43:y-40,70:250]=(95,180,205)
        frame[y+37:y+41,70:250]=(95,180,205)
        self.assertFalse(next_stage_ready(frame))
        self.assertEqual(next_stage_selection(frame),(180,ROWS[1]))
        self.assertIn('选中=(1,)',stage_evidence(frame))
        frame[ROWS[1]-7:ROWS[1]+7,95:109]=(165,180,185)
        self.assertIsNone(next_stage_selection(frame))

    def test_every_supported_next_row_including_last(self):
        for selected in range(1,8):
            with self.subTest(selected=selected):
                self.assertTrue(next_stage_ready(self.image(selected)))

    def test_does_not_replay_completed_or_enter_locked_selection(self):
        self.assertFalse(next_stage_ready(self.image(2, completed=(0,1,2))))
        self.assertFalse(next_stage_ready(self.image(2, locked=range(2,8))))
        self.assertFalse(next_stage_ready(self.image(0)))

    def test_missing_prior_check_unlocked_lower_row_and_multiple_highlights_stop(self):
        self.assertFalse(next_stage_ready(self.image(5, completed=(0,1,3,4))))
        self.assertFalse(next_stage_ready(self.image(2, locked=(4,5,6,7))))
        frame = self.image(2)
        y = ROWS[3]
        frame[y-43:y-40,70:250] = (95,180,205)
        frame[y+37:y+41,70:250] = (95,180,205)
        self.assertFalse(next_stage_ready(frame))

    def test_missing_border_or_wrong_frame_rejected_and_input_unmodified(self):
        frame = self.image(5)
        original = frame.copy()
        self.assertTrue(next_stage_ready(frame))
        np.testing.assert_array_equal(frame, original)
        frame[ROWS[5]+35:ROWS[5]+45,70:250] = 0
        self.assertFalse(next_stage_ready(frame))
        for bad in (None, np.zeros((720,1280,3),np.uint8), original[:,:,0], original.astype(float)):
            self.assertFalse(next_stage_ready(bad))
