"""国服 1920×1080 历练详情左侧六行。仅返回已确认的当前档与最高可用档。"""

NECESSARY = NEEDS = (
    'training_level_selected', 'training_level_row', 'training_level_lock', 'training_level_tier',
)


def level_point(level):
    if type(level) is not int or not 1 <= level <= 6:
        raise ValueError('历练难度必须为一阶至六阶')
    return 210, 145 + 81*(level-1)


def _read_row(frame, hit, y):
    def mark(name, left, right, margin, threshold):
        return hit('training_level_'+name, left, y-margin, right, y+margin, threshold=threshold)

    tier = mark('tier', 184, 271, 22, .80)
    if not tier or abs(tier[1]-y) > 5:
        return None
    selected = mark('selected', 12, 68, 36, .86)
    row = mark('row', 21, 64, 36, .87)
    if bool(row) == bool(selected) or abs((row or selected)[1]-y) > 4:
        return None
    lock = mark('lock', 306, 355, 24, .86)
    # 忽略右上角「新」。同时验证左侧序号、名称亮字、行底色以及右侧锁孔区域。
    name = frame[y-15:y+14, 102:181, :3].min(axis=2)
    roman = frame[y-18:y+18, 52:76, :3].min(axis=2)
    fill = frame[y-15:y+19, 263:296, :3].min(axis=2)
    badge = frame[y-12:y+17, 317:342, :3].min(axis=2)
    if selected:
        if (lock or (fill > 132).mean() < .95 or (badge > 128).mean() < .9
                or (name > 193).sum() < 75 or (roman < 92).sum() < 20):
            return None
        return 'selected'
    if not 8 <= fill.mean() <= 42:
        return None
    if lock:
        if (abs(lock[1]-y) > 5 or (badge > 48).sum() < 160 or (name > 70).sum() > 30
                or (name > 31).sum() < 190 or (roman > 32).sum() < 18):
            return None
        return 'locked'
    if ((name > 80).sum() < 220 or (roman > 76).sum() < 28
            or not 8 <= badge.mean() <= 42 or (badge > 50).sum() > 25):
        return None
    return 'unlocked'


def read_levels(frame, hit):
    if frame is None or len(frame.shape) != 3 or frame.shape[:2] != (1080, 1920) or frame.shape[2] < 3:
        return None
    selected = highest = None
    for level in range(1, 7):
        state = _read_row(frame, hit, level_point(level)[1])
        if state is None:
            return None
        if state == 'locked':
            continue
        if level != (highest or 0)+1:
            return None  # 锁档之间出现亮字，不能断定已连续解锁。
        if state == 'selected':
            if selected is not None:
                return None
            selected = level
        highest = level
    return (selected, highest) if selected is not None else None
