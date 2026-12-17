"""旅馆选门只读导航；只靠近明确可见的战斗门，不操作钩索或随机事件。"""
import re
from unicodedata import normalize

from src.daily_flow.modules.coffee_reward import _read


def room_prompt(frame, task):
    """旅馆明确要求选择下一房间，允许调用方在此状态有界转向寻找门。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return False
    if _read(frame, task, 20, 280, 510, 335) != ('选择一扇门进入下一房间',):
        return False
    words = _read(frame, task, 36, 113, 300, 281)
    progress = [re.fullmatch(r'([1-9][0-9]?)/([1-9][0-9]?)', word) for word in words]
    return ('进度' in words and any('层级难度' in word for word in words)
            and any(value and int(value[1]) < int(value[2]) for value in progress))


def _battle_marker(frame, x, y):
    # 录像中“战斗”正上方为浅色双剑和红色中心。文字和图标须同时存在。
    patch = frame[y-55:y-5, x-30:x+30, :3].astype('int16')
    b, g, r = (patch[:, :, i] for i in range(3))
    pale = (patch.min(axis=2) > 155) & (patch.max(axis=2)-patch.min(axis=2) < 70)
    red = (r > g+15) & (r > b+15) & (r > 100)
    return pale.sum() >= 50 and red.sum() >= 25


def door_action(frame, task):
    """返回 (说明, 动作)；w 仅供调用方前进一小步，每次动作后必须重新取帧。"""
    if not room_prompt(frame, task):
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
