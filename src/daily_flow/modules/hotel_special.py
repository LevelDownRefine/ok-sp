"""旅馆特殊页与免费纪念品选择，不提供消费、退出或重试动作。"""
from src.daily_flow.ocr import read_region_words as _read

MODAL_TITLE = (466, 262, 626, 326)
BATTLE_TITLE = (815, 207, 1104, 279)
SUMMARY_TITLE = (835, 29, 1078, 86)
ROOM_TITLE = (101, 45, 259, 94)
CHOICE_COST = (1550, 888, 1880, 951)
CHOICE_LABEL = (1660, 955, 1790, 1019)
# 实录按钮金底在 y=960..1015。让指针留在下一页灰按钮检测区下方、文字裁区左侧。
CHOICE_CONFIRM = (1610, 1008)
SOUVENIR_STOP = '未确认免费纪念品选择状态，未选择或确认，请手动处理'

MODALS = {
    ('住宿激励',): '住宿激励可能消耗 60/120 精力，未领取或放弃，请手动处理',
    ('客房寻珍',): '这是终止结算确认，未提交，请手动处理',
}


def stop_reason(frame, task) -> str | None:
    """基于实录标题裁区的精确匹配；仅读取，未知画面不猜测。"""
    shape = getattr(frame, 'shape', ())
    if len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3:
        return None
    if not callable(getattr(task, 'ocr', None)):
        return None

    modal = _read(frame, task, *MODAL_TITLE)
    if modal in MODALS:
        return MODALS[modal]
    if _read(frame, task, *BATTLE_TITLE) == ('战斗失败',):
        return '旅馆战斗失败，未终止结算或重新挑战'
    if _read(frame, task, *SUMMARY_TITLE) == ('住宿中止',):
        return '住宿中止，不视为通关，未退出或重新挑战'
    title = _read(frame, task, *ROOM_TITLE)
    if title == ('商店',) and _read(frame, task, 1580, 965, 1743, 1015) == ('购买',):
        return '已到商店，未购买；无足够证据确认免费退出，请手动处理'
    if title == ('纪念品选择',):
        return SOUVENIR_STOP
    return None


def choice_button(frame, task, kind: str) -> str | None:
    """三类选卡共用同一按钮。灰色只能选卡，金色必须读全 F 和确认。"""
    if (_read(frame, task, *ROOM_TITLE) != (kind + '选择',)
            or _read(frame, task, *MODAL_TITLE)
            or _read(frame, task, *CHOICE_COST)):
        return None
    wings = [frame[972:1005, x:r, :3] for x, r in ((1580, 1670), (1764, 1848))]
    label = ''.join(_read(frame, task, *CHOICE_LABEL))
    if label == '确认' and all((part > 100).sum() < 20 for part in wings):
        return '选择'
    # 鼠标盖住“确认”时可能只读到 F；即使卡面高亮也不能提交。
    if label != 'F确认':
        return None
    for part in wings:
        b, g, r = part.mean(axis=(0, 1))
        if g <= 170 or r <= b + 8 or (part.max(axis=2) < 150).sum() >= 20:
            return None
    # 悬停时局部金色会变白，落点周围应仍为连续亮底。
    x, y = CHOICE_CONFIRM
    if frame[y-5:y+6, x-6:x+7, :3].min() < 150:
        return None
    key = frame[976:1000, 1677:1703, :3].min(axis=2)
    # 费用栏实录为空暗底，额外图标或 OCR 漏掉的价格也阻止确认。
    x, y, r, b = CHOICE_COST
    if .50 < (key < 98).mean() < .90 and frame[y:b, x:r, :3].max() < 120:
        return '确认'
    return None


def free_souvenir(frame, task) -> tuple[str, tuple[int, int]] | None:
    """核实免费三选一页，选择第一张；仅该卡高亮和 F 确认同时存在时确认。"""
    shape = getattr(frame, 'shape', ())
    if (len(shape) != 3 or shape[:2] != (1080, 1920) or shape[2] < 3
            or not hasattr(frame, '__array_interface__') or not callable(getattr(task, 'ocr', None))):
        return None

    def light(x, y, r, b):
        return frame[y:b, x:r, :3].min(axis=2)

    # 三列说明纸面和键帽都已就位，排除进场和单卡飞出动画。
    for x in (516, 965, 1413):
        key = light(x-24, 774, x+24, 804)
        if (not 55 <= (key > 120).sum() <= 340 or (key < 75).mean() < .20
                or (light(x-100, 530, x+100, 630) > 165).mean() < .60):
            return None
    if _read(frame, task, 1345, 29, 1479, 87) != ('查看纪念品',):
        return None

    # 金色稀有度本身也会亮边，不能单看卡面颜色；同时核对按钮能否确认。
    edges = [(light(x, 270, x+32, 403) > 179).sum()
             for x in (338, 654, 784, 1111, 1237, 1577)]
    if max(edges[2:]) > 700:
        return None
    button = choice_button(frame, task, '纪念品')
    if button == '选择' and max(edges[:2]) < 700:
        return '选择纪念品', (516, 580)
    if button == '确认' and min(edges[:2]) > 700:
        return '确认纪念品', CHOICE_CONFIRM
    return None
