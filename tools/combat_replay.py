"""Local-only video replay. Pixel features are cues, not gameplay or input facts."""
import argparse
import csv
import math
import os
from pathlib import Path
import tempfile

import cv2
import numpy as np

FIELDS = (
    "frame", "t_s", "clock_light", "objective_light", "lock_hint_light",
    "player_hud_gold", "scene_gold", "scene_red", "q_white_core_d0",
    "q_orange_sectors_d0", "q_white_core_d60", "q_orange_sectors_d60",
    "e_white_core_d0", "e_white_core_d60", "q_input", "q_release",
)
CLIENT_SIZE = (1920, 1080)
# The portable build has image processing but omits OpenCV's video I/O module.
# The public property IDs also let a supplied capture work in this environment.
POS_MSEC = getattr(cv2, "CAP_PROP_POS_MSEC", 0)
FPS = getattr(cv2, "CAP_PROP_FPS", 5)
FRAME_COUNT = getattr(cv2, "CAP_PROP_FRAME_COUNT", 7)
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
    if not capture.isOpened() or not isinstance(every, int) or every < 1:
        raise ValueError("unreadable video or invalid sample spacing")
    fps = float(capture.get(FPS))
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("unreadable video, invalid FPS, or invalid sample spacing")
    expected = float(capture.get(FRAME_COUNT))
    # read() returns False both for EOF and for a decoder failure.
    if not math.isfinite(expected) or not expected.is_integer() or expected <= 0:
        raise ValueError("decoder did not report a valid frame count")
    previous = -1.0
    index = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        client = client_crop(frame, box)
        timestamp = round(float(capture.get(POS_MSEC)) / 1000, 6)
        if not math.isfinite(timestamp) or timestamp < 0 or timestamp <= previous:
            raise ValueError(f"decoder did not provide increasing timestamps at frame {index}")
        previous = timestamp
        if index % every == 0:
            yield dict(frame=index, t_s=f"{timestamp:.6f}", **observe(client))
        index += 1
    if index != expected:
        raise ValueError(f"incomplete or inconsistent video: decoded {index} of {int(expected)} frames")


def _export(output, rows):
    """Publish a complete file without replacing a concurrent writer's output."""
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=output.parent,
                                         prefix=".replay-", suffix=".tmp", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        if os.name == "nt":
            temporary.rename(output)  # Windows refuses an existing destination.
        else:
            os.link(temporary, output)  # POSIX rename would replace the destination.
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--client", nargs=4, type=int, metavar=("X", "Y", "W", "H"), required=True)
    parser.add_argument("--every", type=int, default=3, help="sample every N decoded frames")
    parser.add_argument("--output", type=Path, required=True, help="new feature-only CSV")
    args = parser.parse_args(argv)
    if not args.video.is_file() or args.video.suffix.lower() not in {".mp4", ".mov", ".mkv", ".avi", ".webm"}:
        parser.error("provide a local video file")
    if os.path.lexists(args.output):
        raise FileExistsError(args.output)
    if not callable(getattr(cv2, "VideoCapture", None)):
        parser.error("当前 OpenCV 缺少视频解码功能。请在单独安装 opencv-python-headless 的离线环境运行。")
    capture = cv2.VideoCapture(str(args.video))
    try:
        _export(args.output, replay(capture, args.client, args.every))
    finally:
        capture.release()


if __name__ == "__main__":
    main()
