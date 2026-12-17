"""咖啡工坊日常营业与峰值接手试验，国服 PC 1920×1080。只返回当前帧建议，不直接发键或领奖。"""
import cv2
import numpy as np
from time import monotonic

from src.daily import words_from_boxes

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
_ENTRY = ('daily_tab', 'peak_tab', 'peak_title', 'enter_hint', 'enter_key')
PEAK_OPTION = '接手峰值营业（实验）'


def templates(*, required_only=False):
    keys = (*_MARKS, *_PAGES) if required_only else (*_MARKS, *_PAGES, *_ENTRY)
    return ['sp_auto_coffee_' + key for key in keys]


def _is_peak(frame, peak, theory, peak_title):
    # 相同的日常文字在另一个标签仍存在，轮廓匹配不代表标签已选中。
    return (bool(peak and peak_title) and not theory
            and frame[105:138, 368:468, :3].mean() > 165
            and frame[101:142, 113:234, :3].mean() < 70)


def _known_daily_stage(frame, task):
    # 录像中的「理论与实践」是第七张卡。仅文字唯一匹配时选卡，不借用关卡标题或坐标猜测。
    ocr = getattr(task, 'ocr', None)
    if not callable(ocr):
        return None
    x, y, r, b = 55, 848, 415, 907
    boxes = ocr(frame=frame[y:b, x:r, :3], threshold=.85, log=False, screenshot=False)
    matches = [word for word in words_from_boxes(boxes, r-x, b-y) if word.text == '理论与实践']
    if len(matches) != 1 or not (0 <= matches[0].x < 1 and 0 <= matches[0].y < 1):
        return None
    return x+int(matches[0].x*(r-x)), y+int(matches[0].y*(b-y))


def _business(frame, find, task=None, *, peak_takeover=False):
    # 两个营业页共享标题和底部操作区。峰值营业只允许切到日常页，不交付其启动按钮。
    daily = find('active', 64, 74, 296, 169)
    peak = find('peak_tab', 311, 79, 518, 164, .87)
    theory = find('stage', 526, 192, 841, 314)
    peak_title = find('peak_title', 1232, 185, 1532, 305)
    if peak_takeover:
        if _is_peak(frame, peak, theory, peak_title):
            return {'page': 'peak_setup', 'label': '已确认峰值营业，请在游戏中手动点开始制作'}
        return {'page': 'unknown', 'reason': '请打开咖啡工坊的峰值营业页，再让助手接手'}
    if daily and not peak_title and frame[101:142, 113:234, :3].mean() > 165:
        if not theory:
            stage = _known_daily_stage(frame, task)
            if stage:
                return {'page': 'daily_stage', 'click': stage, 'label': '选中理论与实践'}
            return {'page': 'unknown', 'reason': '未确认理论与实践关卡，请先手动选中'}
        start = find('start', 1523, 881, 1810, 980, .85)
        # 按下后文字变暗，但归一化匹配分数不变。等待亮字，避免暗场误点。
        if start and (frame[912:952, 1613:1725, :3].min(axis=2) > 175).sum() >= 125:
            return {'page': 'list', 'click': start, 'label': '理论与实践 · 开始制作'}
    if _is_peak(frame, peak, theory, peak_title):
        tab = find('daily_tab', 95, 84, 274, 159)
        if tab:
            return {'page': 'stage', 'click': tab, 'label': '切换至日常营业'}
    return {'page': 'unknown'}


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


def _heat_target(frame, label_y):
    # 空槽的灰色准线与“精确火候”同高。只在观察到的布粉控件内定位。
    if not 400 <= label_y <= 495:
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
    if frame is None or frame.shape[:2] != (1080, 1920) or not target_y or not 400 <= target_y <= 495:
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
        self.extras_submitted = False
        self.machine = None
        self.entered = False
        self.peak_frames = 0
        self.peak_seen = False

    def did_click(self, decision):
        """Record the recipe only after the executor actually dispatched Next."""
        if decision.get('label') != '下一步':
            return
        if decision['page'] == 'beans':
            self.order = decision['cards']
            self.order_until = monotonic() + 10
            self.extras_submitted = False
        elif decision['page'] == 'extras':
            self.extras_submitted = True

    def step(self, frame, task, hit):
        previous_machine, self.machine = self.machine, None
        peak_takeover = getattr(task, 'config', {}).get(PEAK_OPTION) is True
        previous_peak_frames, self.peak_frames = self.peak_frames, 0
        if frame is None or frame.shape[:2] != (1080, 1920):
            return {'page': 'unknown'}

        def find(key, x, y, r, b, threshold=.90):
            return hit('coffee_'+key, x, y, r, b, threshold=threshold)

        # 录像出现过白色系统错误框。窗口身份、前台和焦点仍由外层复核。
        if (frame[390:724:6, 540:1290:6, :3].min(axis=2) > 208).mean() > .79:
            return {'page': 'unknown'}

        if peak_takeover and not self.peak_seen and not find('daily', 41, 24, 284, 102):
            return {'page': 'unknown', 'reason': '未确认峰值入口，不会自动接手其它模式'}

        if find('complete', 839, 151, 1080, 244):
            self.order = None
            self.extras_submitted = False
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

        if find('daily', 41, 24, 284, 102):
            self.entered = True
            self.order = None
            self.extras_submitted = False
            decision = _business(frame, find, task, peak_takeover=peak_takeover)
            if peak_takeover:
                if decision['page'] == 'peak_setup':
                    self.peak_frames = previous_peak_frames + 1
                    self.peak_seen = self.peak_frames >= 2
                    if not self.peak_seen:
                        return {'page': 'transition'}
                else:
                    self.peak_seen = False
            return decision

        beans = find('beans', 1426, 135, 1613, 200, .86)
        extras = find('extras', 1426, 135, 1613, 200, .86)
        if beans or extras:
            self.entered = True
            if (beans and extras) or not find('cups' if beans else 'syrup', 1427, 355, 1544, 423, .86):
                return {'page': 'transition'}
            # 切页时已选标志会先消失，等卡片的白色底栏恢复，防止把动画当作未选。
            if frame[337:352, 1446:1471, :3].mean() < 182:
                return {'page': 'transition'}
            # 只缓存第一步已勾选完、可以按“下一步”的那杯，确保第二步不跟随队列上移。
            # 直接从配料页启动则每帧复读首单，由执行层以 cards 连续核对，不复用未确认配方。
            if beans:
                if self.order and not self.extras_submitted:
                    if monotonic() > self.order_until:
                        return {'page': 'stuck', 'label': '咖啡选料提交后仍未确认进入下一步'}
                    # Still displaying the just-submitted panel; never seed a new
                    # recipe from the next guest while the transition is pending.
                    return {'page': 'transition'}
                if self.extras_submitted:
                    # 录像有完成动画跨帧；新版选料面板本身也能结束上一配方。
                    self.order = None
                    self.extras_submitted = False
            elif self.extras_submitted:
                return {'page': 'transition'}
            if extras and self.order and monotonic() > self.order_until:
                return {'page': 'stuck', 'label': '当前订单已超时，停止配料'}
            order = self.order or _order(frame, find)
            if not order:
                return {'page': 'unknown', 'reason': '首单配方未识别，未选料'}
            self.heated = False
            self.foam_armed = True
            panel = 'beans' if beans else 'extras'
            wanted = order[:2] if beans else order[2:]
            slots = [(i, j) for j in (0, 1) for i in range(3)]
            if extras:
                slots.append((0, 2))
            selected = _selections(frame, slots)
            if selected is None:
                return {'page': 'unknown', 'reason': '选料状态尚未稳定'}
            if selected - {_MARKS[k] for k in wanted}:
                return {'page': 'unknown', 'reason': '现有选料与首单冲突，未改动'}
            present = tuple(sorted(selected))
            for key in wanted:
                c, r = _MARKS[key]
                if (c, r) not in selected:
                    return {'page': panel, 'click': (1506+145*c, 277+226*r), 'label': _NAMES[key],
                            'cards': order, 'selected': present}
            if (find('next', 1590, 953, 1742, 1023, .80) and
                    (frame[974:1003, 1644:1721, :3].min(axis=2) > 155).sum() >= 90):
                return {'page': panel, 'click': (1648, 989), 'label': '下一步', 'cards': order, 'selected': present}
            return {'page': 'transition'}

        heat = find('heat', 1305, 396, 1464, 497, .85)
        if heat and find('powder', 1640, 800, 1810, 955, .81):
            self.order = None
            self.extras_submitted = False
            # 刚出现的按钮是暗的。空槽、亮按钮和精确火候同时成立才允许单次按住。
            empty = (frame[516:777, 1271:1287, 2] < 70).mean() > .97
            bright = frame[899:909, 1661:1671, 1].mean() > 210
            if empty and bright and not self.heated:
                self.heated = True
                return {'page': 'brew', 'keys': ('space',), 'seconds': .95, 'label': '火候控制',
                        'target_y': _heat_target(frame, heat[1])}
            return {'page': 'brew'}

        if find('foam', 1640, 800, 1810, 955, .81):
            self.order = None
            self.extras_submitted = False
            offset = _foam_offset(frame)
            if offset is not None:
                if abs(offset) > 40:
                    self.foam_armed = True
                elif abs(offset) <= 21 and self.foam_armed:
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
