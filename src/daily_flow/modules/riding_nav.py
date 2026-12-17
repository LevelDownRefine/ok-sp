"""国服白日大道教堂北区。仅给当前已确认页面的下一步，不操作窗口。"""
from src.daily_flow.modules.riding import _menu

NEEDS = tuple('ride_nav_' + key for key in (
    'places', 'target', 'first', 'chosen', 'district', 'travel',
    'floating', 'race', 'floating_close', 'race_close', 'key', 'talk', 'join', 'leave',
))
AREAS = {'course': (114, 309, 363, 354), 'travel': (1520, 954, 1721, 1021)}


def _map(frame, find):
    # 活动列表和「快速移动」在各赛道间共用，必须先核对右侧详情。
    target = find('target', 91, 302, 400, 358)
    first = find('first', 1360, 25, 1749, 102)
    chosen = find('chosen', 1360, 25, 1760, 102)
    if not target or bool(first) == bool(chosen):
        return None
    if (frame[315:346, 123:355, :3].min(axis=2) > 169).sum() < 285:
        return None
    if first:
        return 'course', target
    if not find('district', 1360, 105, 1610, 163):
        return None
    # 右侧详情会滑入。等第二行选中框和底部按钮亮起。
    if (frame[305:315, 67:341, :3].min(axis=2) > 151).sum() < 330:
        return None
    travel = find('travel', 1510, 951, 1730, 1023, .86)
    if travel and (frame[970:1008, 1560:1675, :3].min(axis=2) > 168).sum() > 240:
        return 'travel', travel
    return None


def _near(frame, task, find):
    # 传送点在接待员正前方。两行浮标同时存在才允许短距离向前。
    for course, event, box in (
            ('floating', 'race', (520, 127, 944, 348)),
            ('floating_close', 'race_close', (505, 124, 926, 322))):
        title = find(course, *box, .80)
        label = find(event, *box, .80)
        if title and label:
            return abs(title[0]-label[0]) < 12 and 29 <= label[1]-title[1] <= 49
    # 接近时字号连续变化，复核两行完整文字，不根据已走时长推测距离。
    if not callable(getattr(task, 'ocr', None)):
        return False
    seen = task.ocr(frame=frame[110:330, 486:958, :3], threshold=.90, log=False, screenshot=False)
    return [''.join(word.name.split()) for word in seen] == ['白日大道教堂北区赛道', '皇家骑术竞技赛']


def step(frame, task, hit):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None

    def find(name, x, y, r, b, threshold=.90):
        return hit('ride_nav_'+name, x, y, r, b, threshold=threshold)

    hud = hit('hud_h', 310, 25, 365, 88, threshold=.84)
    title = hit('ride_title', 73, 25, 341, 112)
    if find('places', 55, 123, 250, 194):
        return None if hud or title else _map(frame, find)
    if title:
        if hud:
            return None
        # 赛前列表和地图活动地点是两个不同页面。
        view = _menu(frame, lambda name, *args: hit('ride_'+name, *args))
        return ('ready', None) if view.get('click') else None

    key = find('key', 914, 495, 980, 596, .82)
    talk = find('talk', 981, 528, 1280, 604)
    join = find('join', 984, 488, 1283, 559)
    leave = find('leave', 980, 566, 1150, 639)
    if key or talk or join or leave:
        # 第一次 F 在对话气泡旁，第二次 F 只接受「参加皇家骑术竞技赛」的上行。
        if not key or bool(talk) == bool(join) or abs(key[1]-(talk or join)[1]) > 5:
            return None
        if hud and talk and not leave and (frame[546:582, 1006:1216, :3].min(axis=2) > 169).sum() > 270:
            return 'talk', 'f'
        if not hud and join and leave and 65 <= leave[1]-join[1] <= 85:
            if (frame[509:545, 1009:1251, :3].min(axis=2) > 169).sum() > 480:
                return 'join', 'f'
        return None

    # F 淡入的第一帧尚不可交互，先停止移动。
    if hud and not find('key', 914, 495, 980, 596, .72) and _near(frame, task, find):
        return 'near', 'w'
    return None
