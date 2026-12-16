"""Local-only video replay. Pixel features are cues, not gameplay or input facts."""
import argparse
import csv
import math
from pathlib import Path

import cv2
import numpy as np

FIELDS = (
    "frame", "t_s", "clock_light", "objective_light", "lock_hint_light",
    "player_hud_gold", "scene_gold", "scene_red", "q_white_core_d0",
    "q_orange_sectors_d0", "q_white_core_d60", "q_orange_sectors_d60",
    "e_white_core_d0", "e_white_core_d60", "q_input", "q_release",
)
CLIENT_SIZE = (1920, 1080)
_DY, _DX = np.ogrid[-45:46, -45:46]
_RING = ((_DX**2 + _DY**2) > 35**2) & ((_DX**2 + _DY**2) < 44**2)


def client_crop(frame, box):
    """Use only an explicit, independently inspected 1920x1080 client box."""
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError("invalid BGR frame")
    x, y, w, h = box
    if (w, h) != CLIENT_SIZE or min(x, y) < 0 or x + w > frame.shape[1] or y + h > frame.shape[0]:
        raise ValueError("client crop must be an in-bounds 1920x1080 box")
    return frame[y:y+h, x:x+w]


def _light(frame, box):
    x, y, r, b = box
    return int(np.count_nonzero(frame[y:b, x:r, :].min(axis=2) > 180))


def _q(frame, x):
    patch = frame[930:1021, x-45:x+46, :]
    b, g, r = patch.astype(np.int16).transpose(2, 0, 1)
    orange = _RING & (r > 207) & (r-g > 44) & (g-b > 16)
    return (_light(frame, (x-27, 948, x+27, 1002)),
            sum(np.count_nonzero(orange[i:j, k:m]) >= 12
                for i, j in ((0, 45), (46, 91)) for k, m in ((0, 45), (46, 91))))


def observe(frame):
    """Cheap photometry only, including two known candidate skill layouts."""
    if frame.shape != (1080, 1920, 3):
        raise ValueError("use the verified client crop before running probes")
    # Ignore edge UI, including account-related corner details. No OCR or ID extraction.
    scene = cv2.resize(frame[250:830, 350:1580], (246, 116), interpolation=cv2.INTER_AREA)
    h, s, v = cv2.cvtColor(scene, cv2.COLOR_BGR2HSV).transpose(2, 0, 1)
    gold = (13 <= h) & (h <= 43) & (s > 85) & (v > 200)
    red = ((h < 12) | (h > 171)) & (s > 130) & (v > 170)
    b, g, r = frame[968:1050, 785:1175, :].astype(np.int16).transpose(2, 0, 1)
    q0, ring0 = _q(frame, 1694)
    q60, ring60 = _q(frame, 1754)
    return dict(clock_light=_light(frame, (870, 140, 999, 214)),
                objective_light=_light(frame, (54, 235, 390, 309)),
                lock_hint_light=_light(frame, (1770, 528, 1905, 574)),
                player_hud_gold=int(np.count_nonzero((r > 175) & (r > g) & (g-b > 30))),
                scene_gold=int(np.count_nonzero(gold)), scene_red=int(np.count_nonzero(red)),
                q_white_core_d0=q0, q_orange_sectors_d0=ring0,
                q_white_core_d60=q60, q_orange_sectors_d60=ring60,
                e_white_core_d0=_light(frame, (1781, 845, 1835, 899)),
                e_white_core_d60=_light(frame, (1841, 845, 1895, 899)),
                q_input="unknown", q_release="unconfirmed")


def replay(capture, box, every):
    capture_open = capture.isOpened()
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if not capture_open or not math.isfinite(fps) or fps <= 0 or every < 1:
        raise ValueError("unreadable video, invalid FPS, or invalid sample spacing")
    previous = -1.0
    index = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        if index == 0 or index % every == 0:
            timestamp = float(capture.get(cv2.CAP_PROP_POS_MSEC)) / 1000
            # Fail closed if the backend omits or repeats sample timestamps.
            if not math.isfinite(timestamp) or timestamp < 0 or timestamp <= previous:
                raise ValueError("decoder did not provide increasing timestamps")
            previous = timestamp
            yield dict(frame=index, t_s=f"{timestamp:.6f}", **observe(client_crop(frame, box)))
        index += 1
    if index == 0:
        raise ValueError("video provided no decodable frames")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--client", nargs=4, type=int, metavar=("X", "Y", "W", "H"), required=True)
    parser.add_argument("--every", type=int, default=3, help="sample every N decoded frames")
    parser.add_argument("--output", type=Path, required=True, help="new feature-only CSV")
    args = parser.parse_args(argv)
    if not args.video.is_file() or args.video.suffix.lower() not in {".mp4", ".mov", ".mkv", ".avi", ".webm"}:
        parser.error("provide a local video file")
    capture = cv2.VideoCapture(str(args.video))
    try:
        rows = iter(replay(capture, args.client, args.every))
        first = next(rows)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            writer.writerow(first)
            writer.writerows(rows)
    finally:
        capture.release()


if __name__ == "__main__":
    main()
