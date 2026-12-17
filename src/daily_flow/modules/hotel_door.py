"""旅馆选门只读导航；只靠近明确可见的战斗门，不操作钩索或随机事件。"""
import re
from unicodedata import normalize

from src.daily_flow.modules.coffee_reward import _read


def parse_progress(words):
    """Read exactly one consistent hotel counter; enemy objectives are not counters."""
    line = ''.join(words)
    if '进度' not in line or '辉煌岁月层级' not in line:
        return None
    # The progress number is a separate OCR box or follows its 进度 label.
    values = {tuple(map(int, m.groups())) for word in words
              if (m := re.fullmatch(r'(?:进度)?([1-9][0-9]*)/([1-9][0-9]*)', word))}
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

    # 大块 OCR 有时会截掉结尾的罗马数字。I 可能是 III 的残缺读数，
    # 只有两次分别裁区识别都明确为 I 才允许按简单难度接手。
    tier = re.search(r'辉煌岁月层级难度(III|II|IV|V|I)$', ''.join(words))
    if tier and tier[1] != 'I':
        return progress, tier[1]
    line = ''.join(_read(frame, task, 28, 235, 410, 280))
    local = re.fullmatch(r'辉煌岁月层级难度(III|II|IV|V|I)', line)
    if not local:
        return progress, None
    if local[1] == 'I' and not tier:
        other = ''.join(_read(frame, task, 50, 238, 370, 276))
        if other != line:
            return progress, None
    return progress, local[1]


def read_progress(frame, task):
    return room_evidence(frame, task)[0]


def room_prompt(frame, task, *, progress=None):
    """Require the current frame's hotel counter and explicit next-room prompt."""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return False
    if _read(frame, task, 20, 280, 510, 335) != ('选择一扇门进入下一房间',):
        return False
    progress = progress or read_progress(frame, task)
    return bool(progress and progress[0] < progress[1])


def _battle_marker(frame, x, y):
    # 录像中“战斗”正上方为浅色双剑和红色中心。文字和图标须同时存在。
    patch = frame[y-55:y-5, x-30:x+30, :3].astype('int16')
    b, g, r = (patch[:, :, i] for i in range(3))
    pale = (patch.min(axis=2) > 155) & (patch.max(axis=2)-patch.min(axis=2) < 70)
    red = (r > g+15) & (r > b+15) & (r > 100)
    return pale.sum() >= 50 and red.sum() >= 25


def door_action(frame, task, *, verified_prompt=False):
    """返回 (说明, 动作)；w 仅供调用方前进一小步，每次动作后必须重新取帧。"""
    if not verified_prompt and not room_prompt(frame, task):
        return None
    targets = []
    for word in task.ocr(frame=frame[140:500,320:1880,:3], threshold=.80,
                         log=False, screenshot=False) or ():
        name = getattr(word, 'name', None)
        if not isinstance(name, str) or ''.join(normalize('NFKC', name).split()) != '战斗':
            continue
        values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
        if any(not isinstance(value, (int,float)) for value in values):
            continue
        x, y, width, height = values
        center = round(x+width/2)+320
        top = round(y)+140
        if (not (20 <= width <= 130 and 10 <= height <= 60
                 and 400 <= center <= 1780 and 170 <= top <= 440)
                or not _battle_marker(frame, center, top)):
            continue
        targets.append(center)
    if not targets:
        return None
    target = min(targets, key=lambda x:(abs(x-960), x))
    offset = target-960
    # 门已靠近时也只微调，不因一次 OCR 偏差大幅甩过头。
    if abs(offset) <= 90:
        return '靠近战斗门', 'w'
    side = 'left' if offset < 0 else 'right'
    return '对准战斗门', side+'_small' if abs(offset) <= 300 else side
