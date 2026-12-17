import csv
import io
from contextlib import redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from tools.combat_replay import FIELDS, FPS, FRAME_COUNT, POS_MSEC, _export, client_crop, main, observe, replay


class FakeCapture:
    def __init__(self, n=3, fps=30, timestamps=None, declared=None):
        self.i, self.n, self.fps = -1, n, fps
        self.timestamps = timestamps
        self.declared = n if declared is None else declared
        self.released = False

    def release(self):
        self.released = True

    def isOpened(self):
        return True

    def get(self, flag):
        if flag == FPS:
            return self.fps
        if flag == FRAME_COUNT:
            return self.declared
        if flag != POS_MSEC:
            raise AssertionError(flag)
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
        for video in (FakeCapture(fps=float("nan")), FakeCapture(timestamps=[0, 0, 24]),
                      FakeCapture(0), FakeCapture(declared=0), FakeCapture(declared=2),
                      FakeCapture(declared=float("nan")), FakeCapture(declared=3.5)):
            with self.subTest(video=video), self.assertRaises(ValueError):
                list(replay(video, (2, 52, 1920, 1080), 2))

    def test_minimal_opencv_explains_missing_decoder(self):
        with tempfile.TemporaryDirectory() as path:
            video, output = Path(path, "local.mp4"), Path(path, "data.csv")
            video.touch()
            errors = io.StringIO()
            with patch.object(cv2, "VideoCapture", None, create=True), redirect_stderr(errors):
                with self.assertRaises(SystemExit) as error:
                    main([str(video), "--client", "2", "52", "1920", "1080", "--output", str(output)])
            self.assertEqual(error.exception.code, 2)
            self.assertIn("opencv-python-headless", errors.getvalue())
            self.assertFalse(output.exists())

    def test_midstream_failure_never_publishes_and_can_retry(self):
        with tempfile.TemporaryDirectory() as path:
            video, output = Path(path, "local.mp4"), Path(path, "data.csv")
            video.touch()
            argv = [str(video), "--client", "2", "52", "1920", "1080", "--output", str(output)]
            for bad in (FakeCapture(n=4, declared=5), FakeCapture(timestamps=[0, 41, 41])):
                with patch.object(cv2, "VideoCapture", return_value=bad, create=True):
                    with self.assertRaises(ValueError):
                        main(argv)
                self.assertTrue(bad.released)
                self.assertEqual(list(Path(path).iterdir()), [video])
            with patch.object(cv2, "VideoCapture", return_value=FakeCapture(), create=True):
                main(argv)
            self.assertTrue(output.exists())

    def test_cancel_and_concurrent_writer_leave_no_partial_file(self):
        with tempfile.TemporaryDirectory() as path:
            out = Path(path, "features.csv")

            def interrupted():
                yield {"frame": 0}
                raise KeyboardInterrupt

            with self.assertRaises(KeyboardInterrupt):
                _export(out, interrupted())
            self.assertEqual(list(Path(path).iterdir()), [])

            def late_writer():
                yield {"frame": 0}
                out.write_text("concurrent", encoding="utf8")

            with self.assertRaises(FileExistsError):
                _export(out, late_writer())
            self.assertEqual(out.read_text(encoding="utf8"), "concurrent")
            self.assertEqual(list(Path(path).iterdir()), [out])

    @unittest.skipUnless(all(hasattr(cv2, name) for name in ("VideoCapture", "VideoWriter", "VideoWriter_fourcc")),
                         "完整视频编解码回归需单独的 opencv-python-headless 环境")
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
