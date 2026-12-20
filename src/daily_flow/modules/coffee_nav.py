"""简中 PC 咖啡工坊地图与到店导航。仅返回当前画面的动作，交互由原 Player 接管。"""

NEEDS = tuple('coffee_nav_' + key for key in (
    'map', 'location', 'pin', 'travel', 'cup', 'counter', 'cup_near', 'counter_near',
))
AREAS = {'travel': (1370, 930, 1850, 1050)}
# 基准画面中正对柜台时杯子的横坐标范围。
CENTER = (807, 855)
# 以下为 AI 默认值，实际步长与镜头偏移待维护者实机补测：宽范围找柜台的区域（以正前方为中心左右各约 400 像素）、
# 横移后至少靠近的像素数、连续无进展次数、纠偏总次数与总秒数。
WIDE = (431, 200, 1231, 488)
STALL_PX, STALL_CAP, ALIGN_CAP, ALIGN_SECONDS = 6, 2, 6, 30


def step(frame, task, hit):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None

    title = hit('coffee_nav_map', 1314, 10, 1625, 106)
    pin = hit('coffee_nav_pin', 43, 213, 264, 305)
    hud = hit('hud_h', 310, 25, 365, 88, threshold=.84)
    if title or pin:
        # 左侧活动和右侧详情须同时指向临河区咖啡工坊。按钮按下或地图切换时文字变暗。
        if hud or not (title and pin and hit('coffee_nav_location', 1341, 106, 1630, 160)):
            return None
        travel = hit('coffee_nav_travel', *AREAS['travel'])
        if travel and (frame[962:1018, 1520:1710, :3].min(axis=2) > 177).sum() >= 300:
            return 'travel', travel
        return None

    if not hud:
        return None
    key = hit('coffee_enter_key', 903, 529, 982, 600, threshold=.78)
    hint = hit('coffee_enter_hint', 986, 526, 1170, 602, threshold=.85)
    if key or hint:
        # 提示出现即停止移动。实际按 F 仍由 Player 连续两帧复核，导航层不按键。
        if (key and hint and abs(key[1]-hint[1]) <= 5 and 128 <= hint[0]-key[0] <= 141
                and (frame[544:587, 1012:1147, :3].min(axis=2) > 175).sum() >= 175):
            return 'ready', None
        return None

    # 角色和镜头高度会让整块标记上下移动。保留正对柜台的横向范围，店名跟随杯子找。
    for suffix in ('', '_near'):
        cup = hit('coffee_nav_cup'+suffix, 731, 200, 915, 488, threshold=.85)
        if not cup or not CENTER[0] <= cup[0] <= CENTER[1]:
            continue
        if _counter(hit, suffix, cup):
            return 'approach', 'w'

    # 未正对时在更宽的范围找同一柜台。远近两套标记都要杯子与店名同列，且彼此指向同一列；
    # 错列、遮挡或两套标记不一致时不纠偏。
    found = []
    for suffix in ('', '_near'):
        cup = hit('coffee_nav_cup'+suffix, *WIDE, threshold=.85)
        if not cup:
            continue
        if not _counter(hit, suffix, cup):
            return None
        found.append(cup[0])
    if not found or max(found)-min(found) > 8 or CENTER[0] <= found[0] <= CENTER[1]:
        return None
    x = found[0]
    # 柜台在正前方左侧时向左横移，右侧时向右横移，画面中的柜台随之移回正前方。
    return 'align', ('a' if x < CENTER[0] else 'd', x)


def _counter(hit, suffix, cup):
    x, y = cup
    text = hit('coffee_nav_counter'+suffix, x-58, y+30, x+58, y+92, threshold=.82)
    return bool(text and abs(x-text[0]) <= 8 and 53 <= text[1]-y <= 69)


def offset(x):
    """杯子横坐标距正前方范围的像素数；左负右正，范围内为 0。"""
    return x-CENTER[0] if x < CENTER[0] else x-CENTER[1] if x > CENTER[1] else 0


class Aligner:
    """记录咖啡柜台的横向纠偏。每次横移后，用下一次稳定的新画面核对效果。

    跨到另一侧、偏差增大或连续无进展即停止，不来回横移；次数和总耗时都有上限。"""

    def __init__(self):
        self.pending = None
        self.count = self.stalls = 0
        self.began = None

    def check(self, key, target, now):
        if self.pending and key in ('align', 'approach'):
            side, before = self.pending
            self.pending = None
            if key == 'approach':
                self.stalls = 0
            else:
                was, now_off = abs(offset(before)), abs(offset(target[1]))
                if target[0] != side:
                    return f'纠偏后咖啡柜台越过正前方（{before}→{target[1]}），已停止以免来回横移'
                if now_off > was+STALL_PX:
                    return f'纠偏后咖啡柜台偏差增大（{before}→{target[1]}），已停止'
                self.stalls = self.stalls+1 if was-now_off < STALL_PX else 0
                if self.stalls >= STALL_CAP:
                    return f'纠偏连续 {self.stalls} 次无进展（{before}→{target[1]}），已停止'
        if key == 'align':
            if self.count >= ALIGN_CAP:
                return f'咖啡柜台纠偏已达 {ALIGN_CAP} 次，仍未对正，已停止'
            if self.began is not None and now-self.began >= ALIGN_SECONDS:
                return f'咖啡柜台纠偏超过 {ALIGN_SECONDS} 秒，仍未对正，已停止'
        return None

    def moved(self, target, now):
        self.pending = target
        self.count += 1
        if self.began is None:
            self.began = now
