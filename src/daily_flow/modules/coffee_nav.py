"""简中 PC 咖啡工坊地图与到店导航。仅返回当前画面的动作，交互由原 Player 接管。"""

NEEDS = tuple('coffee_nav_' + key for key in (
    'map', 'location', 'pin', 'travel', 'cup', 'counter', 'cup_near', 'counter_near',
))
AREAS = {'travel': (1370, 930, 1850, 1050)}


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
        if not cup or not 807 <= cup[0] <= 855:
            continue
        x, y = cup
        text = hit('coffee_nav_counter'+suffix, x-58, y+30, x+58, y+92, threshold=.82)
        if text and abs(x-text[0]) <= 8 and 53 <= text[1]-y <= 69:
            return 'approach', 'w'
    return None
