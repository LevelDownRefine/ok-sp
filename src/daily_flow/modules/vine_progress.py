"""已确认的红蔷薇关卡页左栏，核对当前选中首个未通关且解锁的关卡。"""
import numpy as np


ROWS = (180, 290, 400, 510, 620, 731, 842, 952)


def next_stage_ready(frame) -> bool:
    """只读左栏，不产生点击；调用方另行确认关卡页和开始按钮。"""
    if (not isinstance(frame, np.ndarray) or frame.shape != (1080, 1920, 3)
            or frame.dtype != np.uint8):
        return False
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
    if len(selected) != 1 or selected[0] == 0:
        return False
    i = selected[0]
    # 至少一关已完成，以上连续全勾；本行无勾无锁，以下若有行则全锁。
    return (all(cleared and not locked for cleared, locked in states[:i])
            and states[i] == (False, False)
            and all(locked and not cleared for cleared, locked in states[i+1:]))
