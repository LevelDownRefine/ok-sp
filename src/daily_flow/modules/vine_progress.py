"""已确认的红蔷薇关卡页左栏，核对当前选中首个未通关且解锁的关卡。"""
import numpy as np


ROWS = (180, 290, 400, 510, 620, 731, 842, 952)


def _observe(frame):
    """只读左栏，返回选中项和各行证据，不产生点击。"""
    if (not isinstance(frame, np.ndarray) or frame.shape != (1080, 1920, 3)
            or frame.dtype != np.uint8):
        return (), ()
    area = frame[130:1000, 70:250, :3].astype(np.int16)
    b, g, r = (area[:, :, i] for i in range(3))
    green = (g > 95) & (g-r > 10) & (g-b > 35) & (r > 65)
    pale = (r > 110) & (g > 110) & (b > 90) & (abs(r-g) < 25) & (abs(g-b) < 40)
    gold = (r > 140) & (g > 120) & (b < 180) & (r-b > 30) & (g-b > 15)
    states = []
    selected = []
    for i, center in enumerate(ROWS):
        y = center-130
        cleared = int(green[y-23:y+23, 10:55].sum()) >= 160
        locked = int(pale[y-23:y+23, 10:55].sum()) >= 80
        highlight = (int(gold[y-45:y-35].sum()) >= 220
                     and int(gold[y+35:y+45].sum()) >= 350)
        if highlight:
            selected.append(i)
        states.append((cleared, locked))
    return tuple(selected), tuple(states)


def _next_index(states):
    if len(states) != len(ROWS):
        return None
    i = next((j for j, s in enumerate(states) if s != (True, False)), len(ROWS))
    # 左栏必须显示连续已通过的关卡，紧邻的下一关无勾无锁，其后的关卡全部锁住。
    if (0 < i < len(states) and states[i] == (False, False)
            and all(s == (False, True) for s in states[i+1:])):
        return i
    return None


def next_stage_ready(frame) -> bool:
    selected, states = _observe(frame)
    return len(selected) == 1 and selected[0] == _next_index(states)


def next_stage_selection(frame):
    selected, states = _observe(frame)
    i = _next_index(states)
    if i is not None and len(selected) == 1 and selected[0] < i:
        return 180, ROWS[i]
    return None


def stage_evidence(frame):
    selected, states = _observe(frame)
    labels = {(True,False):'已通关',(False,True):'锁定',(False,False):'无勾锁',(True,True):'冲突'}
    return f'选中={tuple(i+1 for i in selected)}，关卡状态={tuple(labels[s] for s in states)}'
