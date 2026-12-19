"""希尔伯特旅馆战后三选一。每帧只给出一个候选操作，不发送输入。"""
import re

from src.daily_flow.ocr import read_region_words as _read
from src.daily_flow.modules.hotel_special import CHOICE_CONFIRM, choice_button


def courtesy_names(frame, task):
    """同房可能连续发两组礼宾卡。只在需要区分组次时读三张卡名。"""
    if not callable(getattr(task, 'ocr', None)):
        return None
    names = tuple(''.join(_read(frame, task, x-126, 393, x+126, 456))
                  for x in (506, 962, 1416))
    if len(set(names)) == 3 and all(re.fullmatch(r'[\u4e00-\u9fff]{2,12}', n) for n in names):
        return names
    return None


def cards_action(frame, task) -> tuple[str, tuple[int, int]] | None:
    """仅处理中间卡片。动效、遮挡、已选其他卡或无法核对的状态交给外层等待。"""
    shape = getattr(frame, 'shape', ())
    if (len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3
            or not hasattr(frame, '__array_interface__') or not callable(getattr(task, 'ocr', None))):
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

    # 金色礼宾卡悬停时有大片金边，选中才有贯穿两侧的近白色光条。
    # 统计有白光的行数，避免把局部金色花纹当成选中其他卡。
    edges = [light(x, 270, r, 403) for x, r in (
        (322, 366), (651, 690), (784, 812), (1111, 1139), (1237, 1268), (1571, 1606))]
    if kind == '礼宾卡':
        bright = [(edge > 220).any(axis=1).sum() for edge in edges]
        dark_limit, lit_limit = 50, 65
    else:
        bright = [(edge > 179).sum() for edge in edges]
        dark_limit, lit_limit = 60, 180
    if max(bright[:2] + bright[4:]) > dark_limit:
        return None
    left, right = bright[2:4]
    button = choice_button(frame, task, kind)
    if button == '选择' and max(left, right) <= dark_limit:
        return '选择' + kind, (960, 512)
    if button == '确认' and min(left, right) > lit_limit:
        return '确认' + kind, CHOICE_CONFIRM
    return None
