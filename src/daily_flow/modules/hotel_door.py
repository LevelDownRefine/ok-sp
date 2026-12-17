"""旅馆选门只读导航；只靠近明确可见的战斗门，不操作钩索或随机事件。"""
import re
from math import isfinite
from unicodedata import normalize

from src.daily_flow.modules.coffee_reward import _read

_HARD = re.compile(r'辉煌岁月层级难度(III|II|IV|V)(?![IV])')
_EASY = '辉煌岁月层级难度I'


def parse_progress(words):
    """Read exactly one consistent hotel counter; enemy objectives are not counters."""
    if '辉煌岁月层级' not in ''.join(words):
        return None
    # 原生 OCR 可能先返回数值，也可能先返回「进度」。不把远处的目标计数配给它。
    values = set()
    for i, word in enumerate(words):
        match = re.fullmatch(r'(?:进度)?([1-9][0-9]*)/([1-9][0-9]*)', word)
        if not match:
            continue
        if not word.startswith('进度') and '进度' not in words[max(i-1, 0):i+2]:
            return None
        values.add(tuple(map(int, match.groups())))
    if len(values) != 1:
        return None
    current, total = values.pop()
    return (current, total) if current <= total else None


def room_evidence(frame, task):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None, None
    words = _read(frame, task, 30, 108, 395, 281)
    progress = parse_progress(words)
    if progress is None:
        return None, None

    # 强制保留明确的高难度；不能因后面有其他文字而降为局部残缺读数 I。
    wide = ''.join(words)
    if hard := _HARD.search(wide):
        return progress, hard[1]
    line = ''.join(_read(frame, task, 28, 235, 410, 280))
    if hard := _HARD.search(line):
        return progress, hard[1]
    # 靠近门时两处宽裁区都可能只读到「难度」。窄裁区仅用于拦截，不能授权。
    tight = ''.join(_read(frame, task, 30, 240, 290, 275))
    if hard := _HARD.fullmatch(tight):
        return progress, hard[1]
    # I 可能是 III 的残缺读数。只有两处明确为 I 且大块读数无冲突才允许接手。
    if line == _EASY and (wide.endswith(_EASY) or (
            wide.endswith(('辉煌岁月层级', '辉煌岁月层级难度'))
            and ''.join(_read(frame, task, 50, 238, 370, 276)) == _EASY)):
        return progress, 'I'
    return progress, None


def read_progress(frame, task):
    return room_evidence(frame, task)[0]


def room_prompt(frame, task, *, progress=None):
    """Require the current frame's hotel counter and explicit next-room prompt."""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return False
    if ''.join(_read(frame, task, 20, 280, 510, 335)) != '选择一扇门进入下一房间':
        return False
    progress = progress or read_progress(frame, task)
    return bool(progress and progress[0] < progress[1])


def _battle_marker(frame, x, y):
    # 录像中“战斗”正上方为浅色双剑和红色中心。文字和图标须同时存在。
    patch = frame[y-55:y-5, x-30:x+30, :3].astype('int16')
    b, g, r = (patch[:, :, i] for i in range(3))
    pale = (patch.min(axis=2) > 155) & (patch.max(axis=2)-patch.min(axis=2) < 70)
    # 排除金色门框和暖色墙面；图标中心偏紫红。
    red = (r > g+15) & (r > b+15) & (r > 100) & (b >= g-4)
    return pale.sum() >= 50 and red.sum() >= 25


def _battle_targets(frame, task, left, top, right):
    targets = []
    for word in task.ocr(frame=frame[top:500,left:right,:3], threshold=.80,
                         log=False, screenshot=False) or ():
        name = getattr(word, 'name', None)
        if not isinstance(name, str) or ''.join(normalize('NFKC', name).split()) not in ('战斗', '精英战斗'):
            continue
        values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
        if any(not isinstance(value, (int,float)) or not isfinite(value) for value in values):
            continue
        x, y, width, height = values
        center = round(x+width/2)+left
        label_y = round(y)+top
        if (not (20 <= width <= 130 and 10 <= height <= 60
                 and left+80 <= center <= min(1780, right-80) and 170 <= label_y <= 440)
                or not _battle_marker(frame, center, label_y)):
            continue
        targets.append(center)
    return targets


def door_action(frame, task, *, verified_prompt=False):
    """返回 (说明, 动作)；w 仅供调用方前进一小步，每次动作后必须重新取帧。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if not verified_prompt and not room_prompt(frame, task):
        return None
    targets = _battle_targets(frame, task, 320, 140, 1880)
    if not targets:
        # 远门字小、近门靠上时，全宽 OCR 会漏掉「战斗」。同帧缩窄裁区复核。
        targets = _battle_targets(frame, task, 350, 120, 1550)
    if len(targets) != 1:
        return None
    offset = targets[0]-960
    # 门已靠近时也只微调，不因一次 OCR 偏差大幅甩过头。
    if abs(offset) <= 90:
        return '靠近战斗门', 'w'
    side = 'left' if offset < 0 else 'right'
    return '对准战斗门', side+'_small' if abs(offset) <= 300 else side
