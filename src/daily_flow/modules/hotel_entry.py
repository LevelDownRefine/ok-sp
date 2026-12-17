"""希尔伯特旅馆入场识别。只返回当前画面的一步建议，不发送输入。"""
import re
from unicodedata import normalize

from src.daily_flow.modules.coffee_reward import _read

HOTEL = '希尔伯特旅馆'
LAYER = '辉煌岁月层级'
SCROLL_AREA = (74, 138, 306, 978)


def _text(frame, task, box):
    return ''.join(_read(frame, task, *box))


def _bright(frame, box):
    l,t,r,b = box
    return int((frame[t:b,l:r,:3].min(axis=2) > 175).sum()) >= 3000


def _first_selected(frame):
    # 三个已见过难度卡槽上方的白色选中箭头。文字 I 还须由右侧标题复核。
    arrows = [int((frame[922:944,x:x+42,:3].min(axis=2) > 190).sum())
              for x in (140,420,705)]
    return arrows[0] >= 20 and arrows[1] < 20 and arrows[2] < 20


def _hotel_in_list(frame, task):
    l,t,r,b = SCROLL_AREA
    boxes = task.ocr(frame=frame[t:b,l:r,:3], threshold=.80, log=False, screenshot=False)
    names = set()
    found = []
    for word in boxes or ():
        name = getattr(word,'name','')
        if not isinstance(name,str):
            continue
        name = ''.join(normalize('NFKC',name).split())
        names.add(name)
        if name == HOTEL:
            try:
                x = round(l+word.x+word.width/2)
                y = round(t+word.y+word.height/2)
            except (AttributeError,TypeError):
                continue
            if 90 <= x <= 285 and 160 <= y <= 960:
                found.append((x,y))
    if len(found) == 1:
        return '选择希尔伯特旅馆', found[0]
    # 初始活动目录还未滚到旅馆。仅在已见过的上方目录中建议向下滚动。
    if not found and len(names.intersection({'十四日推演','开幕签到','成长叙事','拾星入夜','课题搭档'})) >= 2:
        return '下翻活动列表', 'scroll'


def entry_action(frame, task, hit):
    """返回 (动作名称, 客户区坐标或 esc/f/scroll)，所有消费与未知页均不给动作。"""
    if frame is None or frame.shape[:2] != (1080,1920) or task is None:
        return None
    header = _text(frame,task,(100,29,297,98))
    if HOTEL in header:
        if LAYER in header:
            # 右侧标题和明确 I 文本共同核实选中项，不把 III 的子串当成 I。
            if (_text(frame,task,(1430,97,1650,138)) != LAYER
                    or _text(frame,task,(1539,953,1742,1026)) != '登记入住'):
                return None
            first = _text(frame,task,(119,955,279,1008)) == '难度I'
            difficulty = _text(frame,task,(1430,139,1580,177))
            if (difficulty == '难度I' and first and _first_selected(frame)
                    and _bright(frame,(1515,969,1770,1007))):
                return '登记入住难度I', (1638,989)
            if first and re.fullmatch(r'难度(?:I|II|III|IV|V)',difficulty):
                return '选择简单难度I', (182,982)
            return None
        if (_text(frame,task,(1115,947,1350,1011)) == LAYER
                and '每周报酬' in _text(frame,task,(72,285,235,356))):
            return '选择辉煌岁月层级', (1235,981)
        return None

    interaction = _text(frame,task,(1050,537,1300,590))
    if interaction in (HOTEL,'开启战斗') and _text(frame,task,(913,533,983,599)) == 'F':
        if interaction == HOTEL:
            return '进入希尔伯特旅馆', 'f'
        if (re.fullmatch(r'1/[1-9][0-9]*', _text(frame,task,(49,111,160,187)).replace('进度',''))
                and LAYER in _text(frame,task,(50,238,370,276))
                and _text(frame,task,(72,287,365,328)) == '与目标交互后开启战斗'):
            return '第一房开启战斗', 'f'
        return None

    if _text(frame,task,(103,43,241,91)) == '城中大事':
        if (_text(frame,task,(1620,169,1890,218)) == HOTEL
                and _text(frame,task,(1560,953,1735,1026)) == '前往'
                and _bright(frame,(1490,969,1810,1007))):
            return '前往希尔伯特旅馆', (1650,989)
        return _hotel_in_list(frame,task)
    if ((hit('menu_anchor',250,255,475,355,threshold=.84)
         or _text(frame,task,(402,469,497,497)) == '城中大事')
            and _text(frame,task,(402,589,497,618)) == '城中动向'
            and _text(frame,task,(402,469,497,497)) == '城中大事'):
        return '打开城中大事', (449,482)
    if (hit('hud_h',310,25,365,88,threshold=.84)
            and (hit('hud_tab',1780,1008,1895,1069,threshold=.84)
                 or hit('hud_j',38,134,108,220,threshold=.81))):
        return '打开主菜单', 'esc'
    return None

def room_start(frame, task):
    """This is not a generic F action; the runtime also binds it to the room counter."""
    return (_text(frame, task, (1050,537,1300,590)) == '开启战斗'
            and _text(frame, task, (913,533,983,599)) == 'F'
            and _text(frame, task, (72,287,365,328)) == '与目标交互后开启战斗')
