"""希尔伯特旅馆战后三选一。每帧只给出一个候选操作，不发送输入。"""
from src.daily_flow.modules.coffee_reward import _read


def cards_action(frame, task) -> tuple[str, tuple[int, int]] | None:
    """仅处理中间卡片。动效、遮挡、已选其他卡或无法核对的状态交给外层等待。"""
    shape = getattr(frame, 'shape', ())
    if (len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3
            or not callable(getattr(task, 'ocr', None))):
        return None

    def light(x, y, r, b):
        return frame[y:b, x:r, :3].min(axis=2)

    # 两种页面的槽位略有横向差异。先核对 1、2、3 键帽都在，排除确认后的单卡动画。
    centers = (506, 962, 1416)
    for x in centers:
        key = light(x-24, 774, x+24, 804)
        if not 55 <= (key > 120).sum() <= 340 or (key < 75).mean() < .42:
            return None

    title = _read(frame, task, 1345, 29, 1479, 87)
    if title not in (('查看催化剂',), ('查看礼宾卡',)):
        return None
    kind = title[0][2:]
    for x in centers:
        # 礼宾卡说明是浅色纸面，催化剂说明是蓝底亮字，三列应与标题一致。
        ratio = (light(x-105, 501, x+105, 576) > 165).mean()
        if kind == '礼宾卡' and ratio < .58:
            return None
        if kind == '催化剂' and not .015 < ratio < .40:
            return None

    # 选中后卡片两侧同时出现高亮光边，另两张保持暗边。亮边过渡时不操作。
    edges = [(light(x, 270, r, 403) > 179).sum()
             for x, r in ((322, 358), (651, 690), (784, 812), (1111, 1139),
                          (1237, 1268), (1571, 1606))]
    if max(edges[:2] + edges[4:]) > 60:
        return None
    left, right = edges[2:4]
    # 确认文字两侧应为纯色按钮背景，出现额外价格、图案或遮挡时停止。
    wings = [frame[972:1005, x:r, :3] for x, r in ((1580, 1670), (1764, 1848))]
    if max(left, right) <= 60 and all((part > 100).sum() < 20 for part in wings):
        if _read(frame, task, 1686, 965, 1762, 1012) == ('确认',):
            return '选择' + kind, (960, 512)
    elif min(left, right) > 180:
        for part in wings:
            b, g, r = part.mean(axis=(0, 1))
            if g <= 170 or r <= b + 8 or (part.max(axis=2) < 150).sum() >= 20:
                return None
        # 金色按钮的文字在 F 键帽右侧，点击左半部，避开文字和卡片右上角的刷新。
        key = light(1677, 976, 1703, 1000)
        if (.50 < (key < 98).mean() < .90
                and _read(frame, task, 1707, 964, 1766, 1012) == ('确认',)):
            return '确认' + kind, (1638, 989)
    return None
