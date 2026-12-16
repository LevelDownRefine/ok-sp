"""咖啡工坊日常营业，国服 PC 1920×1080。只返回当前帧建议，不直接发键或领奖。"""
import cv2
import numpy as np

_BEANS = ('fruit', 'wine', 'wood')
_CUPS = ('small', 'medium', 'large')
_EXTRAS = ('milk', 'water', 'vanilla', 'nut', 'sugar')
_MARKS = {'fruit': (0, 0), 'wine': (1, 0), 'wood': (2, 0),
          'small': (0, 1), 'medium': (1, 1), 'large': (2, 1),
          'milk': (0, 0), 'water': (2, 0), 'vanilla': (0, 1),
          'nut': (1, 1), 'sugar': (2, 1), 'cream': (0, 2)}
_NAMES = dict(zip(_MARKS, ('果香型', '酒香型', '木香型', '小杯', '中杯', '大杯',
                          '牛奶', '热水', '香草糖浆', '榛果糖浆', '焦糖糖浆', '雪顶')))
_PAGES = ('beans', 'cups', 'extras', 'syrup', 'next', 'heat', 'powder', 'foam',
          'daily', 'active', 'stage', 'start', 'complete', 'stars', 'paid', 'skip', 'again', 'exit', 'claim')


def templates():
    return ['sp_auto_coffee_' + key for key in (*_MARKS, *_PAGES)]


def _order(frame, find):
    # 首行订单图标会随顾客列表上移。未匹配到的占用格绝不能视作空格。
    items = []
    for i, group in enumerate((_BEANS, _CUPS, _EXTRAS, ('cream',))):
        x = 204 + 100*i
        # 榛果和焦糖瓶轮廓相近，录像中错误颜色也能到 .91。
        threshold = .95 if i == 2 else .85
        hits = [key for key in group if find(key, x-49, 208, x+49, 340, threshold)]
        if len(hits) > 1:
            return None
        if hits:
            if len(items) != i:
                return None
            items.append(hits[0])
        elif i == 0 or frame[244:306, x-31:x+31, :3].std() > 15:
            return None
    return tuple(items)


def _selections(frame, slots):
    selected = set()
    for c, r in slots:
        x, y = 1549+145*c, 225+226*r
        # 圆形选中环、方形勾选框都比空白框亮，动画中间态不操作。
        count = (frame[y-14:y+14, x-14:x+14, :3].min(axis=2) > 142).sum()
        if count >= 205:
            selected.add((c, r))
        elif count > 50:
            return None
    return selected


def _foam_offset(frame):
    # 金色目标带纵向位置随订单变化。箭头尖端靠近目标时会发光，用左侧菱形定位。
    rail = frame[280:792, 1282:1292, :3]
    band = cv2.inRange(rail, (74, 111, 136), (187, 232, 255))
    rows = np.flatnonzero((band > 0).sum(axis=1) >= 6)
    if len(rows) < 87 or not 98 <= rows[-1]-rows[0] <= 110:
        return None
    center = (rows[0]+rows[-1])//2 + 280
    arrow = cv2.inRange(frame[271:804, 1220:1250, :3], (129, 216, 241), (226, 255, 255))
    width = (arrow > 0).sum(axis=1)
    scores = width[15:-15] - .5*(width[:-30]+width[30:])
    if scores.max() < 16:
        return None
    return int(scores.argmax()+286-center)


class Player:
    def __init__(self):
        self.heated = False
        self.foam_armed = True

    def step(self, frame, task, hit):
        if frame is None or frame.shape[:2] != (1080, 1920):
            return {'page': 'unknown'}

        def find(key, x, y, r, b, threshold=.90):
            return hit('coffee_'+key, x, y, r, b, threshold=threshold)

        # 录像出现过白色系统错误框。窗口身份、前台和焦点仍由外层复核。
        if (frame[390:724:6, 540:1290:6, :3].min(axis=2) > 208).mean() > .79:
            return {'page': 'unknown'}

        if find('complete', 839, 151, 1080, 244):
            won = bool(find('stars', 960, 216, 1138, 300, .83))
            paid = find('paid', 853, 520, 1067, 652, .85)
            if paid and find('exit', 616, 945, 795, 1040, .85):
                again = find('again', 1110, 946, 1310, 1039, .84)
            elif (not paid and find('skip', 520, 945, 752, 1040, .85)
                  and find('claim', 1211, 945, 1396, 1040, .84)):
                again = find('again', 853, 946, 1067, 1039, .84)
            else:
                return {'page': 'transition'}
            # 宝箱 1/1 不是每日次数，也不代表末关。领奖要消耗 20 空闲行程，永不返回该坐标。
            return {'page': 'result', 'won': won, 'again': again, 'next': None, 'last': None}

        if find('daily', 41, 24, 284, 102) and find('active', 64, 74, 296, 169):
            if find('stage', 526, 192, 841, 314):
                start = find('start', 1523, 881, 1810, 980, .85)
                if start:
                    return {'page': 'list', 'click': start, 'label': '理论与实践 · 开始制作'}
            return {'page': 'unknown'}

        beans = find('beans', 1426, 135, 1613, 200, .86)
        extras = find('extras', 1426, 135, 1613, 200, .86)
        if beans or extras:
            if (beans and extras) or not find('cups' if beans else 'syrup', 1427, 355, 1544, 423, .86):
                return {'page': 'transition'}
            # 切页时已选标志会先消失，等卡片的白色底栏恢复，防止把动画当作未选。
            if frame[337:352, 1446:1471, :3].mean() < 182:
                return {'page': 'transition'}
            order = _order(frame, find)
            if not order:
                return {'page': 'unknown'}
            self.heated = False
            self.foam_armed = True
            panel = 'beans' if beans else 'extras'
            wanted = order[:2] if beans else order[2:]
            slots = [(i, j) for j in (0, 1) for i in range(3)]
            if extras:
                slots.append((0, 2))
            selected = _selections(frame, slots)
            if selected is None or selected - {_MARKS[k] for k in wanted}:
                return {'page': 'unknown'}
            for key in wanted:
                c, r = _MARKS[key]
                if (c, r) not in selected:
                    return {'page': panel, 'click': (1506+145*c, 277+226*r), 'label': _NAMES[key]}
            if (find('next', 1590, 953, 1742, 1023, .80) and
                    (frame[974:1003, 1644:1721, :3].min(axis=2) > 155).sum() >= 90):
                return {'page': panel, 'click': (1648, 989), 'label': '下一步'}
            return {'page': 'transition'}

        if find('heat', 1305, 396, 1464, 497, .85) and find('powder', 1640, 800, 1810, 955, .81):
            # 刚出现的按钮是暗的。空槽、亮按钮和精确火候同时成立才允许单次按住。
            empty = (frame[516:777, 1271:1287, 2] < 70).mean() > .97
            bright = frame[899:909, 1661:1671, 1].mean() > 210
            if empty and bright and not self.heated:
                self.heated = True
                return {'page': 'brew', 'keys': ('space',), 'seconds': .95, 'label': '火候控制'}
            return {'page': 'brew'}

        if find('foam', 1640, 800, 1810, 955, .81):
            offset = _foam_offset(frame)
            if offset is not None:
                if abs(offset) > 40:
                    self.foam_armed = True
                elif abs(offset) <= 21 and self.foam_armed:
                    self.foam_armed = False
                    return {'page': 'foam', 'keys': ('space',), 'seconds': .07, 'label': '牛奶打发'}
            return {'page': 'foam'}
        return {'page': 'unknown'}
