"""红藤秘弈 · 红蔷薇。每次仅根据当前客户区给出一个动作，不发送输入。"""
import re

from src.daily_flow.modules.vine_rules import RANKS, VALUES, choose, score

KEYS = ('title', 'rose', 'challenge', 'start', 'goal', 'blank', 'shop', 'next',
        'refresh', 'failed', 'items', 'again', 'again2', 'exit', 'exit_free', 'cost',
        'size', 'order', 'play', 'play_off', 'discard', 'rule')
NEEDS = tuple('vine_' + k for k in (
    *KEYS, *(p+r for p in 'rs' for r in RANKS),
    *('d'+str(i) for i in range(5)), *(p+str(i) for p in 'pa' for i in range(1, 5))))


def _suit(frame, x, y):
    # 大图案按颜色投票，避开牌角的小点数、重叠边缘和相邻手牌。
    a = frame[y+21:y+110, x+5:x+77, :3].astype('int16')
    b, g, r = [a[:, :, i] for i in range(3)]
    counts = sorted(((int(mask.sum()), name) for mask, name in (
        ((r-b > 38) & (r-g > 37), 'R'), ((g-r > 21) & (g-b > 7), 'G'),
        ((b-r > 28) & (b-g > 17), 'B'), ((r-b > 40) & (g-b > 25) & (r-g < 60), 'Y'))))
    if counts[-1][0] >= 400 and counts[-1][0] > 1.4*counts[-2][0]:
        return counts[-1][1]


def _one(hit, keys, prefix, region, threshold):
    found = [v for v in keys if hit(prefix+str(v), *region, threshold=threshold)]
    return found[0] if len(found) == 1 else None


def read_hand(frame, hit):
    cards, raised = [], []
    for i in range(8):
        x = 546+110*i
        up = frame[753:777, x+29:x+62, :3].mean() > 210
        y = 764 if up else 827
        if up:
            raised.append(i)
        rank = _one(hit, RANKS, 's' if up else 'r', (x-33, y-28, x+32, y+29), .825)
        suit = _suit(frame, x, y)
        if not rank or not suit or rank+suit in cards:
            return None
        cards.append(rank+suit)
    if len(raised) > 5:
        return None
    return tuple(cards), tuple(raised)


def _text(frame, task, box):
    if task is None or not hasattr(task, 'ocr'):
        return ''
    import cv2
    x, y, r, b = box
    crop = cv2.resize(frame[y:b, x:r, :3], None, fx=2, fy=2)
    return ''.join(v.name for v in task.ocr(frame=crop, threshold=.82, log=False, screenshot=False)).replace(' ', '')


def _result(frame, task, hit):
    # 领奖前后按钮位置不同。不会生成「领取奖励」坐标，也不据胜负推断末关。
    lost = hit('failed', 806, 140, 1114, 251, threshold=.85)
    if not lost and _text(frame, task, (798, 146, 1122, 259)) not in ('竞秘胜利', '竞秘成功'):
        return {'page': 'unknown'}
    again = None
    if hit('exit', 536, 946, 714, 1031) and hit('cost', 1200, 891, 1410, 967):
        again = hit('again', 848, 948, 1090, 1025, threshold=.84)
    elif hit('exit_free', 595, 948, 811, 1020):
        again = hit('again2', 1090, 948, 1374, 1025, threshold=.84)
    return {'page': 'result', 'won': not bool(lost), 'again': again, 'next': None, 'last': None}


class Player:
    def __init__(self):
        self._key = self._choice = None

    def step(self, frame, task, hit):
        unknown = {'page': 'unknown'}
        if frame is None or frame.shape[:2] != (1080, 1920):
            return unknown

        def match(name, *box, threshold=.90):
            return hit('vine_'+name, *box, threshold=threshold)

        if match('items', 837, 353, 1082, 465, threshold=.84):
            return _result(frame, task, match)
        if match('title', 56, 24, 318, 111) and match('rose', 211, 312, 517, 470):
            point = match('challenge', 1535, 871, 1810, 1012, threshold=.84)
            if point:
                return {'page': 'challenge', 'click': point, 'label': '挑战红蔷薇'}
        if match('start', 312, 442, 623, 581) and match('goal', 1190, 467, 1460, 605):
            point = match('blank', 800, 911, 1143, 1012, threshold=.81)
            if point:
                self._key = None
                return {'page': 'round', 'click': point, 'label': '回合开始'}
        if match('shop', 342, 192, 677, 298) and match('refresh', 612, 902, 866, 1020):
            point = match('next', 1060, 901, 1335, 1037, threshold=.84)
            if point:
                self._key = None
                return {'page': 'shop', 'click': point, 'label': '下一回合'}
        if (not match('size', 897, 979, 1031, 1048, threshold=.86)
                or not match('order', 282, 853, 431, 946, threshold=.85)
                or not match('discard', 623, 653, 719, 725, threshold=.81)
                or match('rule', 831, 187, 1095, 326)):
            return unknown
        data = read_hand(frame, match)
        if not data:
            return unknown
        cards, raised = data
        active = bool(raised)
        if not match('play' if active else 'play_off', 1164, 657, 1255, 726, threshold=.84):
            return unknown
        discards = _one(match, range(5), 'd', (693, 657, 734, 726), .84)
        plays = _one(match, range(1, 5), 'a' if active else 'p', (1228, 657, 1275, 726), .84)
        if discards is None or plays is None:
            return unknown
        key = cards, discards, plays
        if key != self._key:
            scores = _text(frame, task, (1496, 137, 1882, 181))
            nums = re.findall(r'\d+', scores)
            needed = int(nums[1])-int(nums[0]) if len(nums) == 2 and '我方' in scores and '对方' in scores else None
            self._choice = choose(cards, discards, plays, needed)
            self._key = key
        action, chosen, kind, points = self._choice
        wanted = set(chosen)
        extra = set(raised)-wanted
        missing = wanted-set(raised)
        if extra or missing:
            slot = min(extra or missing)
            # 点选后原位置落在牌外，避免指针一直遮住翻起牌的中心图案。
            point = (581+110*slot, 780 if extra else 965)
            label = ('取消' if extra else '选择')+f'第{slot+1}张'
        elif action == 'discard':
            if not discards or frame[675:705, 578:617, :3].mean() > 110:
                return unknown
            point, label = (601, 692), '弃牌'
        else:
            if frame[675:705, 1101:1141, :3].mean() < 151:
                return unknown
            point, label = (1117, 692), '出牌·'+kind
        return {'page': 'hand', 'click': point, 'label': label, 'cards': cards, 'selected': raised,
                'choice': chosen, 'action': action, 'kind': kind, 'estimate': points, 'plays': plays, 'discards': discards}
