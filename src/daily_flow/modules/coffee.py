"""咖啡工坊，国服 PC 1920×1080。只返回当前帧建议，不直接发键或领奖。"""
# Adapted from silverpalace-auto/coffee/coffee.py (cb9afc49), foam and fast run.
# Copyright (c) 2026 Gloaming02 MIT — licenses/silverpalace-auto-MIT.txt
import cv2
import numpy as np
from time import monotonic

from src.daily_flow.modules.coffee_business import (
    MODE, MODES, DAILY, NEW, PEAK, FAST, END, REPLAY, LAST, business, end_step, options,
)
from src.daily_flow.modules.coffee_order import BEANS, CUPS, EXTRAS, recipe
from src.daily_flow.modules.coffee_reward import result_view
from src.daily_flow.ocr import read_region_words as _read
_MARKS = {'fruit': (0, 0), 'wine': (1, 0), 'wood': (2, 0),
          'small': (0, 1), 'medium': (1, 1), 'large': (2, 1),
          'milk': (0, 0), 'water': (2, 0), 'vanilla': (0, 1),
          'nut': (1, 1), 'sugar': (2, 1), 'cream': (0, 2)}
_NAMES = dict(zip(_MARKS, ('果香型', '酒香型', '木香型', '小杯', '中杯', '大杯',
                          '牛奶', '热水', '香草糖浆', '榛果糖浆', '焦糖糖浆', '雪顶')))
_MARKS['ice'] = (1, 0)
_NAMES['ice'] = '冰块'
_PAGES = ('beans', 'cups', 'extras', 'syrup', 'next', 'heat', 'powder', 'foam',
          'daily', 'active', 'stage', 'start', 'complete', 'stars', 'paid', 'skip', 'again', 'exit', 'claim')
_ENTRY = ('daily_tab', 'peak_tab', 'peak_title', 'enter_hint', 'enter_key')


def templates(*, required_only=False):
    keys = (*BEANS, *CUPS, *(k for k in EXTRAS if k != 'ice'), *_PAGES)
    if not required_only:
        keys += _ENTRY
    return ['sp_auto_coffee_' + key for key in keys]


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


def _heat_target(frame, label_y):
    # 空槽的灰色准线与“精确火候”同高。只在观察到的布粉控件内定位。
    if not 360 <= label_y <= 745:
        return None
    center = int(label_y)
    rows = frame[center-12:center+13, 1269:1286, :3].mean(axis=(1, 2))
    best = int(rows.argmax())
    if not 100 < rows[best] < 180 or (rows > 100).sum() > 5:
        return None
    return center-12+best


def _heat_top(strip):
    # 1920×1080 客户区的火候条，y=320..789。
    rows = strip.mean(axis=1)
    if rows[:25].mean() > 55:
        return None
    filled = (rows[:, 2] > 155) & (rows[:, 1] > 125) & (rows[:, 0] > 60)
    indices = np.flatnonzero(filled)
    if len(indices) < 5:
        return 790 if (rows[:, 2] < 70).mean() > .94 else None
    if indices[-1] < len(rows)-10 or int(indices[-1]-indices[0]+1) > len(indices)+8:
        return None
    return int(indices[0])+320


def heat_release(frame, target_y=449):
    """按住期间每个新帧调用。True 松开，False 继续，None 无可靠读数，外层须设硬超时。"""
    if frame is None or frame.shape[:2] != (1080, 1920) or not target_y or not 360 <= target_y <= 745:
        return None
    top = _heat_top(frame[320:790, 1269:1286, :3])
    if top == 790 and _heat_target(frame, target_y) is None:
        return None
    # 30 fps 样本中每帧约上升 12 px，预留一帧给截图和松键。
    return None if top is None else top <= target_y+14


class Player:
    def __init__(self):
        self.heated = False
        self.foam_armed = True
        self.order = None
        self.order_until = 0.
        self.machine = None
        self.entered = False
        self.started = False
        self.playing = False
        self.level = self.cleared = None
        self.phase = None
        self.cups = 0
        self.foam_previous = None

    def sent(self, state):
        """派发成功才推进，识别帧和重复帧不计杯。"""
        page = state['page']
        if page == 'list':
            self.started, self.level = True, state.get('level')
        elif page in ('pause', 'leave', 'end', 'summary'):
            self.phase = page
        elif state.get('label') == '下一步':
            if page == 'beans':
                self.phase = 'beans'
            elif page == 'extras' and self.phase == 'beans':
                self.phase = 'extras'

    def step(self, frame, task, hit):
        previous_machine, self.machine = self.machine, None
        if frame is None or frame.shape[:2] != (1080, 1920):
            return {'page': 'unknown'}

        def find(key, x, y, r, b, threshold=.90):
            return hit('coffee_'+key, x, y, r, b, threshold=threshold)

        mode, allow_end, *_ = options(getattr(task, 'config', {}))
        if mode not in MODES or (mode == FAST and not allow_end):
            return {'page': 'stuck', 'label': '请确认营业模式，五杯速刷需单独授权提前结束经营'}
        # 录像出现过白色系统错误框。窗口身份、前台和焦点仍由外层复核。
        if (frame[390:724:6, 540:1290:6, :3].min(axis=2) > 208).mean() > .79:
            return {'page': 'unknown'}

        if find('complete', 839, 151, 1080, 244):
            self.order = None
            result = result_view(frame, task, hit)
            if result:
                return result
            if (mode == PEAK and self.phase != 'summary' and self.entered
                    and _read(frame, task, 820, 150, 1130, 316) == ('营业完成', '经营评分')
                    and _read(frame, task, 645, 800, 1275, 1050) in
                    (('点击空白处继续',), ('点击空白继续',))):
                return {'page': 'summary', 'click': (960, 860), 'label': '营业完成 · 继续'}
            return {'page': 'transition'}

        if self.phase in ('pause', 'leave', 'end', 'summary'):
            if mode == FAST and self.level == LAST and self.cups == 5:
                return end_step(frame, task, self.phase)
            return {'page': 'transition'}

        if find('daily', 41, 24, 284, 102):
            self.entered = True
            self.order = None
            if self.started or self.playing:
                return {'page': 'transition'}
            return business(frame, task, find, mode, self.cleared)

        beans = find('beans', 1426, 135, 1613, 200, .86)
        extras = find('extras', 1426, 135, 1613, 200, .86)
        if mode == FAST and (not self.started or self.level != LAST):
            if beans or extras or find('powder', 1640, 800, 1810, 955, .81) or find('foam', 1640, 800, 1810, 955, .81):
                return {'page': 'stuck', 'label': '五杯速刷须从「理论与实践」开局，不能中途接手'}
        if beans or extras:
            self.entered = self.playing = True
            if (beans and extras) or not find('cups' if beans else 'syrup', 1427, 355, 1544, 423, .86):
                return {'page': 'transition'}
            # 切页时已选标志会先消失，等卡片的白色底栏恢复，防止把动画当作未选。
            if frame[337:352, 1446:1471, :3].mean() < 182:
                return {'page': 'transition'}
            # 只缓存第一步已勾选完、可以按“下一步”的那杯，确保第二步不跟随队列上移。
            # 直接从配料页启动则每帧复读首单，由执行层以 cards 连续核对，不复用未确认配方。
            if beans:
                self.order = None
            if extras and self.order and monotonic() > self.order_until:
                return {'page': 'stuck', 'label': '当前订单已超时，停止配料'}
            order = self.order
            if not order or '?' in order:
                current = recipe(frame, find, bool(extras))
                if order and (not current or len(order) != len(current)
                              or any(k not in ('?', v) for k, v in zip(order, current))):
                    return {'page': 'unknown'}
                order = current
            if not order:
                return {'page': 'unknown'}
            if mode == FAST:
                if beans and self.phase == 'brewed':
                    self.cups += 1
                    self.phase = None
                if (beans and self.phase is not None) or (extras and self.phase != 'beans'):
                    return {'page': 'transition'}
                if self.cups == 5:
                    if beans and _selections(frame, [_MARKS[k] for k in BEANS+CUPS]) == set():
                        return {'page': 'pause', 'keys': ('esc',), 'label': '五杯完成 · 暂停', 'cards': order}
                    return {'page': 'transition'}
            self.heated = False
            self.foam_armed = True
            self.foam_previous = None
            panel = 'beans' if beans else 'extras'
            wanted = [k for k in order if k in (BEANS+CUPS if beans else EXTRAS)]
            slots = [(i, j) for j in (0, 1) for i in range(3)]
            if extras:
                slots.append((0, 2))
            selected = _selections(frame, slots)
            if selected is None or selected - {_MARKS[k] for k in wanted}:
                return {'page': 'unknown'}
            for key in wanted:
                c, r = _MARKS[key]
                if (c, r) not in selected:
                    return {'page': panel, 'click': (1506+145*c, 277+226*r), 'label': _NAMES[key],
                            'cards': order, 'selected': tuple(sorted(selected))}
            if (find('next', 1590, 953, 1742, 1023, .80) and
                    (frame[974:1003, 1644:1721, :3].min(axis=2) > 155).sum() >= 90):
                if beans:
                    self.order, self.order_until = order, monotonic()+10
                return {'page': panel, 'click': (1648, 989), 'label': '下一步', 'cards': order,
                        'selected': tuple(sorted(selected))}
            return {'page': 'transition'}

        heat = find('heat', 1305, 396, 1464, 497, .85) or find('heat', 1305, 335, 1464, 770, .85)
        if heat and find('powder', 1640, 800, 1810, 955, .81):
            self.entered = self.playing = True
            self.order = None
            if self.phase == 'extras':
                self.phase = 'brewed'
            # 刚出现的按钮是暗的。空槽、亮按钮和精确火候同时成立才允许单次按住。
            empty = (frame[516:777, 1271:1287, 2] < 70).mean() > .97
            bright = frame[899:909, 1661:1671, 1].mean() > 210
            if empty and bright and not self.heated:
                target = _heat_target(frame, heat[1])
                if not target and not 400 <= heat[1] <= 495:
                    return {'page': 'brew'}
                self.heated = True
                return {'page': 'brew', 'keys': ('space',), 'seconds': .95, 'label': '火候控制',
                        'target_y': target}
            return {'page': 'brew'}

        if find('foam', 1640, 800, 1810, 955, .81):
            self.entered = self.playing = True
            self.order = None
            offset = _foam_offset(frame)
            if offset is not None:
                now = monotonic()
                speed = 0
                if self.foam_previous and now-self.foam_previous[0] < .15:
                    speed = max(-26, min(26, offset-self.foam_previous[1]))
                self.foam_previous = now, offset
                if abs(offset + speed*.8) <= 21 and self.foam_armed:
                    self.foam_armed = False
                    return {'page': 'foam', 'keys': ('space',), 'seconds': .07, 'label': '牛奶打发'}
            return {'page': 'foam'}
        # 到店后仅响应同一行的 F 键与咖啡工坊图标、文字，不对其他交互提示按键。
        if not self.entered:
            hint = find('enter_hint', 986, 526, 1170, 602)
            key = hint and find('enter_key', 903, 529, 982, 600)
            if (key and abs(key[1]-hint[1]) <= 5 and 128 <= hint[0]-key[0] <= 141
                    and (frame[544:587, 1012:1147, :3].min(axis=2) > 175).sum() >= 175):
                self.machine = key, hint
                if self.machine == previous_machine:
                    self.entered = True
                    return {'page': 'enter', 'keys': ('f',), 'seconds': .06, 'label': '进入咖啡工坊'}
                return {'page': 'transition'}
        return {'page': 'unknown'}
