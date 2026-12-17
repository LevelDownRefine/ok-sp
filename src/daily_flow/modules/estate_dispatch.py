"""识别已在执行的协助经营，禁止当成空队或可领。未接入领取/派遣。"""
from dataclasses import dataclass
import re

from src.daily import words_from_boxes


@dataclass(frozen=True)
class RunningDispatch:
    name: str
    seconds: int


def read_running_dispatch(frame, task):
    from unicodedata import normalize
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None

    def read(x, y, r, b):
        img = frame[y:b, x:r, :3]
        words = words_from_boxes(task.ocr(frame=img, threshold=.82, log=False, screenshot=False),
                                 r-x, b-y)
        return [''.join(normalize('NFKC', w.text).casefold().split()) for w in words]

    left = read(80, 23, 400, 116)
    if ('buildingdetails' not in left and '建筑详情' not in left
            and '地产详情' not in left):
        return None
    panel = read(1350, 203, 1900, 556)
    if not any(w in ('assistantteam', '协助队伍', '协助小队') for w in panel):
        return None
    if not any(w in ('assistancerewards', '协助奖励') for w in panel):
        return None
    # Both a positive countdown and the exact Recall button distinguish an
    # already active team from assigning characters (which shows duration).
    times = [m.groups() for t in panel if (m := re.fullmatch(r'(\d{1,2}):([0-5]\d):([0-5]\d)', t))]
    controls = read(1380, 942, 1870, 1076)
    if len(times) != 1 or sum(t in ('recall', '召回') for t in controls) != 1:
        return None
    h, m, s = map(int, times[0])
    seconds = h*3600 + m*60 + s
    if not 0 < seconds <= 86400:
        return None
    # Read only the property title and exclude the ownership line.
    pieces = read(1440, 108, 1845, 147)
    return RunningDispatch(pieces[0], seconds) if len(pieces) == 1 and pieces[0] else None
