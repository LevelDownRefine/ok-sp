"""红藤秘弈 · 红蔷薇。每次仅根据当前客户区给出一个动作，不发送输入。"""
import re

from src.daily_flow.modules.vine_rules import RANKS, VALUES, choose, score

KEYS = ('title', 'rose', 'challenge', 'start', 'goal', 'blank', 'shop', 'next',
        'refresh', 'failed', 'items', 'again', 'again2', 'exit', 'exit_free', 'cost',
        'size', 'order', 'play', 'play_off', 'discard', 'rule', 'notice',
        'stage_title', 'stage_rose', 'stage_rules', 'stage_progress', 'stage_finish',
        'stage_resume', 'stage_begin', 'win_banner', 'win_round', 'win_ten', 'win_clue')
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
    # 未选牌的最后一次出牌。旧模板有光标重叠，另用同格无遮挡的“1”复核。
    # 新旧模板命中同一数字只计一次；与 2～4 同时命中仍拒绝该帧。
    if prefix == 'p' and 1 not in found and hit('p1_clear', 1235, 673, 1265, 710, threshold=.94):
        found.append(1)
    return found[0] if len(found) == 1 else None


def read_hand(frame, hit, count=8):
    if count not in (8, 9):
        return None
    cards, raised = [], []
    for i in range(count):
        x = (546+110*i) if count == 8 else (534+98*i)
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


def _stage(frame, match):
    """只用最下方免费开始/继续按钮。左侧结算、进度和侧栏奖励均不交给动作层。"""
    unknown = {'page': 'unknown'}
    if not (match('stage_rose', 445, 793, 737, 944, threshold=.83)
            and match('stage_rules', 1428, 154, 1608, 227)):
        return unknown
    progress = match('stage_progress', 1570, 886, 1748, 949)
    finish = match('stage_finish', 1491, 946, 1627, 1030, threshold=.86)
    resume = match('stage_resume', 1692, 950, 1861, 1031, threshold=.86)
    begin = match('stage_begin', 1587, 950, 1750, 1031, threshold=.86)
    if resume and progress and finish and not begin:
        label, point = '继续游戏', resume
    elif begin and not (resume or progress or finish):
        label, point = '开始竞秘', begin
    else:
        return unknown
    x, y = point
    if not (975 <= y <= 1003 and abs(x-(1777 if resume else 1668)) <= 22):
        return unknown
    if frame[y-16:y+16, x-74:x-51, :3].mean() < 165:
        return unknown
    return {'page': 'stage', 'click': point, 'label': label}


class Player:
    def __init__(self):
        self._key = self._choice = None
        self.read_pass = 0
        self.levels = {}

    def step(self, frame, task, hit):
        unknown = {'page': 'unknown'}
        if frame is None or frame.shape[:2] != (1080, 1920):
            return unknown

        def match(name, *box, threshold=.90):
            # 已通过牌桌多处标志后才会读到牌角和计数。仅在重新识别时逐档放宽。
            if self.read_pass and len(name) == 2:
                if name[0] in 'pad' and name[1].isdigit():
                    threshold = max(.79, threshold - .02 * self.read_pass)
                elif name[0] in 'rs' and name[1] in RANKS:
                    threshold = max(.785, threshold - .015 * self.read_pass)
            return hit('vine_'+name, *box, threshold=threshold)

        if match('notice', 870, 355, 1050, 469, threshold=.86):
            return {'page': 'stuck', 'label': '出现确认提示，未继续红藤操作，请手动核对'}
        if match('items', 837, 353, 1082, 465, threshold=.84):
            return _result(frame, task, match)
        if match('failed', 806, 140, 1114, 251, threshold=.85):
            # 先显示统计页，待底部提示完全出现后再继续。下一屏有独立的领奖和重试。
            prompt = match('summary_blank', 779, 939, 1139, 1057, threshold=.81)
            if (match('summary_score', 610, 467, 860, 586, threshold=.84)
                    and match('summary_type', 1082, 469, 1306, 572, threshold=.84)
                    and prompt and 936 <= prompt[0] <= 984 and 986 <= prompt[1] <= 1021
                    and not match('cost', 1200, 891, 1410, 967)):
                self._key = None
                return {'page':'loss_summary', 'click':prompt, 'label':'竞秘失败 · 点击空白继续'}
            return unknown
        if match('stage_title', 62, 13, 284, 131):
            return _stage(frame, match)
        if match('win_banner', 301, 454, 597, 562, threshold=.83):
            # 桌边回合胜利和整局结算不同。继续提示未出现时等待，不能点击中央弹窗。
            if (match('win_round', 345, 546, 486, 619, threshold=.84)
                    and match('win_ten', 433, 546, 560, 619, threshold=.84)
                    and match('win_clue', 1233, 397, 1540, 502, threshold=.85)
                    and match('blank', 800, 911, 1143, 1012, threshold=.81)):
                self._key = None
                return {'page': 'round_win', 'click': (960, 969), 'label': '回合胜利继续'}
            return unknown
        if match('title', 56, 24, 318, 111) and match('rose', 211, 312, 517, 470):
            point = match('challenge', 1535, 871, 1810, 1012, threshold=.84)
            # 字样比入场动画更早可见，按下后暗底仍可匹配。排除滑入和已按下画面。
            if (point and 1668 <= point[0] <= 1695 and 938 <= point[1] <= 941
                    and (frame[916:965, 1521:1828, :3].min(axis=2) > 167).sum() >= 11000):
                return {'page': 'challenge', 'click': point, 'label': '挑战红蔷薇'}
            return unknown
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
        count = 8 if match('size', 897, 979, 1031, 1048, threshold=.83) else None
        if count is None and _text(frame, task, (897, 979, 1031, 1048)) == '9/9':
            count = 9
        if (count is None
                or not match('order', 282, 853, 431, 946, threshold=.82)
                or not match('discard', 623, 653, 719, 725, threshold=.81)
                or match('rule', 831, 187, 1095, 326)):
            return unknown
        data = read_hand(frame, match) if count == 8 else read_hand(frame, match, count)
        if not data:
            return {'page': 'unknown', 'reason': '手牌未读全'}
        cards, raised = data
        active = bool(raised)
        if not match('play' if active else 'play_off', 1164, 657, 1255, 726, threshold=.81):
            return {'page':'unknown','reason':'出牌按钮未确认'}
        discards = _one(match, range(5), 'd', (693, 657, 734, 726), .84)
        plays = _one(match, range(1, 5), 'a' if active else 'p', (1228, 657, 1275, 726), .84)
        if discards is None or plays is None:
            return {'page': 'unknown', 'reason': '出牌或弃牌剩余次数未读全'}
        key = cards, discards, plays, tuple(sorted(self.levels.items()))
        if key != self._key:
            scores = _text(frame, task, (1496, 137, 1882, 181))
            nums = re.findall(r'\d+', scores)
            needed = int(nums[1])-int(nums[0]) if len(nums) == 2 and '我方' in scores and '对方' in scores else None
            self._choice = choose(cards, discards, plays, needed, levels=self.levels)
            if callable(getattr(task, 'info_set', None)):
                task.info_set('牌局决策', f'还差 {needed if needed is not None else "未知"}，'
                              f'出牌余 {plays}，弃牌余 {discards}，{self._choice[2]} 估分 {self._choice[3]}')
            self._key = key
        action, chosen, kind, points = self._choice
        wanted = set(chosen)
        extra = set(raised)-wanted
        missing = wanted-set(raised)
        if extra or missing:
            slot = min(extra or missing)
            # 点选后原位置落在牌外，避免指针一直遮住翻起牌的中心图案。
            x = 581+110*slot if len(cards) == 8 else 569+98*slot
            point = (x, 780 if extra else 965)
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
                'hand_size': len(cards),
                'choice': chosen, 'action': action, 'kind': kind, 'estimate': points, 'plays': plays, 'discards': discards}
