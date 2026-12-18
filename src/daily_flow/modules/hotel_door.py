"""旅馆选门只读导航；只靠近明确可见的战斗门或补给门，不操作钩索或随机事件。"""
import re
from math import isfinite
from time import monotonic
from unicodedata import normalize

from src.daily_flow.ocr import read_region_words as _read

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


def _battle_targets(frame, task, left, top, right, supplies, *, near=False):
    targets = []
    for word in task.ocr(frame=frame[top:(230 if near else 500),left:right,:3], threshold=.80,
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
                and left+80 <= center <= min(1780, right-80) and (85 if near else 145) <= label_y <= 440):
            continue
        if near and (name == '补给商店' or label_y >= 170):
            continue
        if name == '补给商店':
            if width <= 110 and height <= 38 and _supply_marker(frame, center, label_y):
                supplies.append((center, label_y))
        elif _battle_marker(frame, center, label_y):
            targets.append((center, label_y))
    return targets


def door_action(frame, task, *, verified_prompt=False, track=None):
    """先核对门标；多门时选可区分的目标，直到确认换房才解锁。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if not verified_prompt and not room_prompt(frame, task):
        return None
    supplies = []
    targets = _battle_targets(frame, task, 320, 140, 1880, supplies)
    if not targets:
        # 远门字小、近门靠上时，全宽 OCR 会漏掉「战斗」。同帧缩窄裁区复核。
        targets = _battle_targets(frame, task, 350, 120, 1550, supplies)
    if not targets or (track is not None and track.kind == '战斗门' and
                       not any(abs(x-track.x) <= 80 and abs(y-track.y) <= 55 for x,y in targets)):
        # 高位门标也可能在两侧。扩大的是识别区，不是起步区。
        high = _battle_targets(frame, task, 320, 65, 1880, [], near=True)
        for x, y in high:
            if not any(abs(x-u) <= 12 and abs(y-v) <= 15 for u,v in targets):
                targets.append((x,y))
    if track is not None:
        track.block_search = False
        track.door_counts = len(targets), len(supplies)
        track.door_stage = '未识别到经图标核对的门'
    if track is not None and track.kind:
        # 旧目标被遮住时，绝不能从另一扇门开启新的走路授权。
        positions = targets if track.kind == '战斗门' else supplies
        nearby = [q for q in positions if abs(q[0]-track.x) <= 80 and abs(q[1]-track.y) <= 55]
        if len(nearby) != 1:
            any_door = bool(targets or supplies)
            track.block_search = any_door
            track.door_stage = ('原锁定门附近有多个候选' if len(nearby) > 1 else
                                '只看到其他门，原锁定门不在局部' if any_door else '原锁定门未被识别')
            if not any_door and track.kind == '战斗门' and track.template_reads < 2:
                track.template_reads += 1
                recovered = track.follow(frame)
                if recovered:
                    track.block_search = True
                    track.door_stage = '局部补读找回同门'
                    # 模板单独补回中线时继续等文字，不能从静止开始按 W。
                    return recovered if recovered[1].endswith('_small') else None
            return None
        # 用已锁定的门标模板确认同一对象，不能只靠另一次 OCR 坐标。
        previous = track.x, track.y, track.scale
        follow = track.follow(frame)
        if follow and max(abs(track.x-nearby[0][0]), abs(track.y-nearby[0][1])) <= 30:
            track.template_reads = 0
            track.door_stage = '同一门已续跟'
            return follow
        track.x, track.y, track.scale = previous
        track.door_stage = track.reason or 'OCR 与原门跟踪位置不一致'
        track.block_search = True
        return None
    if targets:
        ranked = sorted(targets, key=lambda q: abs(q[0]-960))
        if len(ranked) > 1 and abs(ranked[1][0]-960)-abs(ranked[0][0]-960) < 60:
            if track is not None:
                track.block_search = True
                track.door_stage = '多个战斗门优先级接近'
            return None
        (x, y), kind = ranked[0], '战斗门'
    elif not targets and supplies and all(abs(x-supplies[0][0]) <= 12 and abs(y-supplies[0][1]) <= 12
                                          for x, y in supplies):
        (x, y), kind = supplies[0], '补给门'
    else:
        return None
    if track is not None:
        track.lock(frame, x, y, kind)
        track.door_stage = '首次锁定门标'
    return _direction(x, kind)


def _direction(x, kind):
    offset = x-960
    # 门已靠近时也只微调，不因一次 OCR 偏差大幅甩过头。
    if abs(offset) <= 90:
        return '靠近'+kind, 'w'
    side = 'left' if offset < 0 else 'right'
    return '对准'+kind, side+'_small' if abs(offset) <= 300 else side


def _portal(frame, x, top):
    """只在已确认的近门下方找发光横沿、暗色门洞及两侧木框。"""
    import numpy as np
    area = frame[:440,x-320:x+320,:3]
    line = area[:,280:360,1].mean(axis=1)
    lo, hi = max(0,top-64), top+32
    rise = line[lo+12:hi+12] - line[lo:hi]
    y = int(rise.argmax())+lo+6
    if rise.max() < 35 or line[y+80:y+110].mean() > 65:
        return None
    band = area[y+65:y+125].mean(axis=0)
    wood = band[:,2]-band[:,0] > 42
    edges = np.flatnonzero(np.convolve(wood.astype('int16'), np.ones(10), 'same') >= 9)
    left, right = edges[edges<320], edges[edges>=320]
    if not left.size or not right.size:
        return None
    l, r = int(left[-1]), int(right[0])
    if l > 265 or r < 375 or not 170 <= r-l <= 500:
        return None
    glow = area[y+6:y+20,l+35:r-35].mean(axis=(0,1))
    if glow[1] < 60 or glow[2]-glow[0] < 32:
        return None
    return x+(l+r)//2-320, y, r-l


class DoorTrack:
    """沿用刚确认的房号、选门提示和门标。持键时只比对局部画面，不等待 OCR。"""
    kind = None
    reason = ''
    block_search = False
    door_counts = (0, 0)
    door_stage = ""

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
        # 远处战斗门逐渐放大，钩索光圈会独立移动。只缩放初次 OCR 确认的字样，
        # 图标的颜色另作核验。补给门和字样不清晰的画面仍要求整块门标匹配。
        text = cv2.GaussianBlur(self.mark, (5,5), 1)[54:78,11:-11]
        self.labels = []
        if kind == '战斗门' and text.std() >= 15:
            for i in range(-1, 14):
                scale = 1 + i*.08
                self.labels.append(cv2.resize(text, None, fx=scale, fy=scale))
        self.scale = 1
        self.template_reads = 0
        self.portal = None

    def _locate(self, frame, reach):
        import cv2
        # 相邻帧只在当前尺寸附近搜索，不允许另一个相似目标接管跟踪。
        labels = self.labels[max(0,self.scale-1):self.scale+2]
        width = 50 if labels else 34
        left, right = max(320, self.x-reach-width), min(1880, self.x+reach+width)
        top = max(0, self.y-(80 if labels else 134))
        bottom = min(500, self.y+(130 if labels else 105))
        area = cv2.cvtColor(frame[top:bottom,left:right,:3], cv2.COLOR_BGR2GRAY)
        if labels:
            area = cv2.GaussianBlur(area, (5,5), 1)
        threshold = .82 if labels else .72
        found = None
        for index, template in enumerate(labels or [self.mark], max(0,self.scale-1)):
            scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
            _, best, _, (u,v) = cv2.minMaxLoc(scores)
            if best < threshold:
                continue
            scores[max(0,v-16):v+17,max(0,u-16):u+17] = 0
            x = left+u+template.shape[1]//2
            y = top+v+(0 if labels else 54)
            if scores.max() >= threshold or (found and (abs(x-found[1]) > 16 or abs(y-found[2]) > 16)):
                self.reason = '门标不唯一'
                return None
            if not found or best > found[0]:
                found = best, x, y, index
        return found

    def follow(self, frame, *, turning=False, walking=False):
        import cv2
        self.reason = '画面无效'
        if not self.kind or frame is None or frame.shape[:2] != (1080,1920):
            return None
        self.reason = '房号、难度或选门提示变化'
        for original, current in zip(self.hud, self._hud(frame)):
            if original.std() < 10 or cv2.matchTemplate(current, original, cv2.TM_CCOEFF_NORMED).max() < .82:
                return None
        # 近门字样会从顶部移出。仅持键中可延续同一门洞，不能用门框起步或转向。
        if walking and self.portal:
            self.reason = '近门不再可见'
            x, top, width = self.portal
            current = _portal(frame, x, top)
            if not current or monotonic() > self.portal_until:
                return None
            cx, cy, size = current
            if (abs(cx-960) > 90 or abs(cx-x) > 55 or cy > top+10
                    or not width-18 <= size <= width+90):
                return None
            self.portal = current
            self.reason = ''
            return '靠近'+self.kind, 'w'
        reach = 420 if turning else 80
        self.reason = '门标失配'
        found = self._locate(frame, reach)
        if not found:
            return None
        _, x, y, index = found
        if abs(x-self.x) > reach or abs(y-self.y) > 80:
            return None
        marker = _battle_marker if self.kind == '战斗门' else _supply_marker
        minimum_y = 55 if self.kind == '战斗门' else 145
        self.reason = '门标图案未确认'
        if not (400 <= x <= 1780 and minimum_y <= y <= 440 and marker(frame, x, y)):
            return None
        self.x, self.y, self.scale = x, y, index
        if walking and self.labels and y <= 110 and abs(x-960) <= 90:
            portal = _portal(frame, x, y+110)
            if portal and abs(portal[0]-960) <= 90 and abs(portal[0]-x) <= 55:
                self.portal = portal
                self.portal_until = monotonic()+.8
        self.reason = ''
        # Enter at the original +/-90. Only extend the margin for an already
        # tracked battle door while W is held, not for new starts or supply doors.
        if walking and self.kind == '战斗门' and abs(x-960) <= 125:
            return '靠近'+self.kind, 'w'
        return _direction(x, self.kind)
