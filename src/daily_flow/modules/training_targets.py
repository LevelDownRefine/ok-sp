"""按所选历练定位目标。地图只接受直达入口。"""
TARGET = '历练目标'
OFF = '不刷'
EXERCISE = '实战锻炼·三阶'
ANALYSIS = '动机分析·三阶'
MONEY = '资金筹集·三阶'
TARGETS = (EXERCISE, ANALYSIS, MONEY)


def indirect(hit):
    return bool((hit('training_notice', 878, 360, 1046, 476, .86)
                 and hit('training_indirect', 655, 463, 1265, 591, .86))
                or (hit('training_track', 1664, 940, 1842, 1032, .85)
                    and hit('training_nearby', 1396, 940, 1595, 1032, .85)))


def direct(frame, hit):
    # 「前往 / 追踪」与「快速移动」在同一底栏。只接受完整的一枚长按钮。
    if indirect(hit):
        return None
    button = hit('training_travel', 1490, 932, 1793, 1035, .84)
    if (button and hit('training_direct_left', 1385, 943, 1496, 1040, .78)
            and hit('training_direct_right', 1755, 942, 1888, 1040, .78)
            and (frame[975:1000, 1460:1540, :3].min(axis=2) > 153).mean() > .80):
        return button


def recognize(frame, task, hit, target):
    from src.daily_flow.modules.training_run import Scene, _read, _balance
    if target not in (ANALYSIS, MONEY) or indirect(hit):
        return Scene()
    name = target.split('·')[0]
    def words(box):
        return tuple(w.text.strip().replace(' ', '') for w in _read(task,frame,box))

    def find(key, *region, threshold=.87):
        return hit('training_'+key, *region, threshold)

    if find('heading', 560,182,784,290):
        if find('target', 510,276,805,382):
            point = find('prep_entry', 260,378,460,487)
            return Scene('prep',point,_balance(task,frame,1571)) if point else Scene()
        if not find('prep', 255,383,447,490):
            return Scene()
        key, x = ('analysis',1174) if target == ANALYSIS else ('money',1557)
        if find(key, x-35,287,x+132,374):
            point = find('go', x-10,412,x+132,490,threshold=.83)
            if point:
                return Scene('list',point,_balance(task,frame,1571))
        return Scene()

    if find('travel_cost', 1482,851,1779,962,threshold=.86):
        point = direct(frame, hit)
        if point and words((1412,33,1614,92)) == (name,):
            return Scene('travel',point)
        return Scene()

    if find('fee',1553,877,1808,964):
        point = find('enter',1525,950,1817,1035,threshold=.83)
        if (point and words((97,37,276,98)) == (name,)
                and words((1432,88,1668,157)) == (target,)):
            return Scene('enter',point,_balance(task,frame,1623))
        return Scene()

    if hit('hud_h',310,25,365,88,.84):
        # 只在目标正前方显示同名日常筹备标记时允许传送后的短距离接近。
        if words((641,214,1056,464)) == (name, '日常筹备'):
            return Scene('gate_walk')
    return Scene()
