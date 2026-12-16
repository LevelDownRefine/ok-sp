import csv
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from tools.combat_replay import FIELDS, client_crop, main, observe, replay


class FakeCapture:
    def __init__(self, n=3, fps=30, timestamps=None):
        self.i, self.n, self.fps = -1, n, fps
        self.timestamps = timestamps

    def isOpened(self):
        return True

    def get(self, flag):
        if flag == cv2.CAP_PROP_FPS:
            return self.fps
        return (1000 * self.i / 30 if self.timestamps is None
                else self.timestamps[self.i])

    def read(self):
        self.i += 1
        return self.i < self.n, np.zeros((1134, 1924, 3), np.uint8)


class ReplayTests(unittest.TestCase):
    def test_crop_respects_supplied_box_and_checks_bounds(self):
        frame = np.zeros((1134, 1924, 3), np.uint8)
        frame[52, 2] = (5, 6, 7)
        self.assertEqual(client_crop(frame, (2, 52, 1920, 1080))[0, 0].tolist(), [5, 6, 7])
        for box in ((2, 55, 1920, 1080), (-1, 52, 1920, 1080), (0, 0, 1280, 720)):
            with self.subTest(box=box), self.assertRaises(ValueError):
                client_crop(frame, box)

    def test_scene_fire_and_white_orange_skill_are_not_q_receipts(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[255:500, 370:730] = (10, 140, 245)
        cv2.circle(frame, (1694, 975), 39, (20, 145, 245), 6)
        frame[959:985, 1680:1707] = [250, 250, 250]
        result = observe(frame)
        self.assertGreater(result["scene_gold"], 0)
        self.assertEqual(result["q_orange_sectors_d0"], 4)
        self.assertEqual((result["q_input"], result["q_release"]), ("unknown", "unconfirmed"))
        self.assertNotIn("action", result)

    def test_other_layout_is_separate_and_no_success_inferred(self):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        cv2.circle(frame, (1754, 975), 40, (20, 145, 245), 5)
        result = observe(frame)
        self.assertLess(result["q_orange_sectors_d0"], result["q_orange_sectors_d60"])
        self.assertEqual(result["q_orange_sectors_d60"], 4)
        self.assertEqual(result["q_release"], "unconfirmed")

    def test_replay_uses_available_video_timestamps_and_samples(self):
        rows = list(replay(FakeCapture(timestamps=[0, 45, 120]), (2, 52, 1920, 1080), 2))
        self.assertEqual([(r["frame"], r["t_s"]) for r in rows], [(0, "0.000000"), (2, "0.120000")])

    def test_rejects_invalid_fps_duplicate_time_empty_video(self):
        for video in (FakeCapture(fps=float("nan")), FakeCapture(timestamps=[0, 0, 24]), FakeCapture(0)):
            with self.subTest(video=video), self.assertRaises(ValueError):
                list(replay(video, (2, 52, 1920, 1080), 1))

    def test_cli_decodes_only_synthetic_video_and_exports_no_identifiers(self):
        with tempfile.TemporaryDirectory() as path:
            video = Path(path, "local-placeholder.avi")
            out = Path(path, "features.csv")
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, (1920, 1080))
            self.assertTrue(writer.isOpened())
            try:
                for _ in range(4):
                    writer.write(np.zeros((1080, 1920, 3), np.uint8))
            finally:
                writer.release()
            argv = [str(video), "--client", "0", "0", "1920", "1080", "--every", "2", "--output", str(out)]
            main(argv)
            with out.open() as stream:
                rows = csv.DictReader(stream)
                self.assertEqual(tuple(rows.fieldnames), FIELDS)
                self.assertEqual([r["frame"] for r in rows], ["0", "2"])
            self.assertNotIn(video.name, out.read_text())
            with self.assertRaises(FileExistsError):
                main(argv)
