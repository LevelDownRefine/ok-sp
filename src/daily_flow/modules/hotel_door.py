"""旅馆选门只读导航；只靠近明确可见的战斗门或补给门，不操作钩索或随机事件。"""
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


def _supply_marker(frame, x, y):
    # 第三房出口的蓝色天平旁有紫色菱形。房内商人也叫补给商店，但无此门标。
    patch = frame[y-52:y-3,x-22:x+22,:3].astype('int16')
    b,g,r = (patch[:,:,i] for i in range(3))
    icon = (b > 110) & (b > r+28) & (b > g+10)
    side = frame[y-54:y+6,x+32:x+85,:3].astype('int16')
    b,g,r = (side[:,:,i] for i in range(3))
    purple = (b > 85) & (b > g+24) & (r > g+8)
    return icon.sum() >= 60 and (patch.min(axis=2)>155).sum() >= 65 and purple.sum() >= 35


def _battle_targets(frame, task, left, top, right, supplies):
    targets = []
    for word in task.ocr(frame=frame[top:500,left:right,:3], threshold=.80,
                         log=False, screenshot=False) or ():
        name = getattr(word, 'name', None)
        if not isinstance(name, str):
            continue
        name = ''.join(normalize('NFKC', name).split())
        if name not in ('战斗', '精英战斗', '补给商店'):
            continue
        values = tuple(getattr(word, key, None) for key in ('x','y','width','height'))
        if any(not isinstance(value, (int,float)) or not isfinite(value) for value in values):
            continue
        x, y, width, height = values
        center = round(x+width/2)+left
        label_y = round(y)+top
        if not (20 <= width <= 130 and 10 <= height <= 60
                and left+80 <= center <= min(1780, right-80) and 145 <= label_y <= 440):
            continue
        if name == '补给商店':
            if width <= 110 and height <= 38 and _supply_marker(frame, center, label_y):
                supplies.append((center, label_y))
        elif label_y >= 170 and _battle_marker(frame, center, label_y):
            targets.append((center, label_y))
    return targets


def door_action(frame, task, *, verified_prompt=False, track=None):
    """OCR 核对唯一门标；只在当前选门动作内跟踪该目标。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if not verified_prompt and not room_prompt(frame, task):
        return None
    supplies = []
    targets = _battle_targets(frame, task, 320, 140, 1880, supplies)
    if not targets:
        # 远门字小、近门靠上时，全宽 OCR 会漏掉「战斗」。同帧缩窄裁区复核。
        targets = _battle_targets(frame, task, 350, 120, 1550, supplies)
    if len(targets) == 1:
        (x, y), kind = targets[0], '战斗门'
    elif not targets and supplies and all(abs(x-supplies[0][0]) <= 12 and abs(y-supplies[0][1]) <= 12
                                          for x, y in supplies):
        (x, y), kind = supplies[0], '补给门'
    else:
        return None
    if track is not None:
        track.lock(frame, x, y, kind)
    return _direction(x, kind)


def _direction(x, kind):
    offset = x-960
    # 门已靠近时也只微调，不因一次 OCR 偏差大幅甩过头。
    if abs(offset) <= 90:
        return '靠近'+kind, 'w'
    side = 'left' if offset < 0 else 'right'
    return '对准'+kind, side+'_small' if abs(offset) <= 300 else side


class DoorTrack:
    """沿用刚确认的房号、选门提示和门标。持键时只比对局部画面，不等待 OCR。"""
    kind = None

    @staticmethod
    def _hud(frame):
        import cv2
        # 取亮字，减少走动时墙面、光照对透明 HUD 的影响。
        for l,t,r,b in ((49,149,127,183), (52,243,267,270), (76,293,302,321)):
            yield cv2.threshold(cv2.cvtColor(frame[t:b,l:r,:3], cv2.COLOR_BGR2GRAY),
                                 135, 255, cv2.THRESH_TOZERO)[1]

    def lock(self, frame, x, y, kind):
        import cv2
        self.kind = kind
        self.hud = tuple(line[4:-4,4:-4] for line in self._hud(frame))
        self.x, self.y = x, y
        self.mark = cv2.cvtColor(frame[y-54:y+25,x-34:x+34,:3], cv2.COLOR_BGR2GRAY)

    def follow(self, frame, *, turning=False):
        import cv2
        if not self.kind or frame is None or frame.shape[:2] != (1080,1920):
            return None
        for original, current in zip(self.hud, self._hud(frame)):
            if original.std() < 10 or cv2.matchTemplate(current, original, cv2.TM_CCOEFF_NORMED).max() < .82:
                return None
        # 转向后目标可横移；步行中只接受连续的小幅位移。匹配原图，不逐帧换模板。
        reach = 420 if turning else 80
        left, right = max(320, self.x-reach-34), min(1880, self.x+reach+34)
        top, bottom = max(65, self.y-134), min(500, self.y+105)
        area = cv2.cvtColor(frame[top:bottom,left:right,:3], cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(area, self.mark, cv2.TM_CCOEFF_NORMED)
        _, best, _, (u,v) = cv2.minMaxLoc(scores)
        if best < .72:
            return None
        scores[max(0,v-16):v+17,max(0,u-16):u+17] = 0
        if scores.max() >= .72:
            return None
        x, y = left+u+34, top+v+54
        marker = _battle_marker if self.kind == '战斗门' else _supply_marker
        minimum_y = 170 if self.kind == '战斗门' else 145
        if not (400 <= x <= 1780 and minimum_y <= y <= 440 and marker(frame, x, y)):
            return None
        self.x, self.y = x, y
        return _direction(x, self.kind)
