"""按所选历练定位目标。地图只接受直达入口。"""
TARGET = '历练目标'
OFF = '不刷'
EXERCISE = '实战锻炼·三阶'
# 仅列实录里出现过「快速移动」的副本。所选三阶仍须在入口实时核对。
# 分别为历练页分类、卡片标识、名称区域、该卡的前往按钮区域。
ROUTES = {
    '燃烧实验·三阶': ('potential', 'flame', (760,285,940,370), (797,412,929,490)),
    '重力实验·三阶': ('potential', 'gravity', (760,490,940,575), (797,616,929,705)),
    '狼王的狩猎·三阶': ('gear', 'wolf', (525,282,695,372), (601,790,745,880)),
    '乱党的骚动·三阶': ('gear', 'riot', (1080,282,1261,372), (1165,790,1310,880)),
}
TARGETS = (EXERCISE, *ROUTES)
TABS = {'potential': (262,474,510,593), 'gear': (262,566,510,691)}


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
    if target not in ROUTES or indirect(hit):
        return Scene()
    tab, key, title_area, action_area = ROUTES[target]
    name = target.split('·')[0]

    def words(box):
        return tuple(w.text.strip().replace(' ', '') for w in _read(task,frame,box))

    def find(key, *region, threshold=.87):
        return hit('training_'+key, *region, threshold)

    if find('heading', 560,182,784,290):
        title = find(key, *title_area)
        if not title:
            point = find(tab, *TABS[tab])
            if not point or find(tab+'_on', *TABS[tab], threshold=.98):
                return Scene()
            return Scene('prep',point,_balance(task,frame,1571))
        if find(tab+'_on', *TABS[tab], threshold=.89):
            point = find(tab+'_go', *action_area, threshold=.83)
            if point:
                return Scene('list',point,_balance(task,frame,1571))
        return Scene()

    if find('travel_cost', 1482,851,1779,962,threshold=.86):
        point = direct(frame, hit)
        if point and find(key+'_map',1362,14,1646,114):
            return Scene('travel',point)
        return Scene()

    if find('fee',1553,877,1808,964):
        point = find('enter',1525,950,1817,1035,threshold=.83)
        if (point and words((97,37,276,98)) == (name,)
                and words((1432,88,1668,157)) == (target,)):
            return Scene('enter',point,_balance(task,frame,1623))
        return Scene()

    if hit('hud_h',310,25,365,88,.84):
        # 传送后只允许朝正前方的同名、同分类标记短距离接近。
        category = '潜质探索' if tab == 'potential' else '行装整顿'
        if words((641,214,1056,464)) == (name, category):
            return Scene('gate_walk')
    return Scene()
