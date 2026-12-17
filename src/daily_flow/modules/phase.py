"""实验性阶段计划单卡领取。不导航事件目标、不跳阶段。"""
import re
from unicodedata import normalize

import cv2

from src.daily_flow.contracts import ModuleStatus
from src.daily_flow.modules.reward_cycle import RewardModule
from src.daily_flow.modules.reward_ui import HOME, MENU, ESC, Snapshot, Target, CLOSE, OVERLAY, PC, Profile


PHASE = 'phase_plan'
CLAIM = 'phase_event_claim'
ENTRY_KEY = 'phase_entry'
CARD_X = (236, 582, 928, 1274, 1620)
HEADINGS = frozenset({'phaseplan', '阶段计划'})
EVENT_HEADERS = frozenset({'completedevents', '已完成事件', '已完成事项', '已完成任务'})
CLAIM_LABELS = frozenset({'claim', '领取'})


def normalized(value):
    return ''.join(normalize('NFKC', value).casefold().split())


def _scan(frame, task, region):
    x, y, r, b = region
    img = cv2.resize(frame[y:b, x:r, :3], None, fx=2, fy=2)
    return tuple((normalized(box.name),
                  (round(x + (box.x+box.width/2)/2), round(y + (box.y+box.height/2)/2)))
                 for box in task.ocr(frame=img, threshold=.86, log=False, screenshot=False)
                 if box.name.strip())


def _line(frame, task, region, pattern, *, score_floor=.88, contrast=False):
    x, y, r, b = region
    image = frame[y:b, x:r, :3]
    if contrast:
        grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        image = cv2.cvtColor(cv2.createCLAHE(2, (4, 4)).apply(grey), cv2.COLOR_GRAY2BGR)
    image = cv2.resize(image, None, fx=3, fy=3)
    result = task.executor.ocr_lib('default').ocr(image, det=False)[0]
    if not result or len(result) != 1:
        return None
    text, score = result[0]
    if score >= score_floor:
        return re.fullmatch(pattern, normalized(text))
    return None


def _ratio(result):
    if not result:
        return None
    n, d = map(int, result.groups())
    return (n, d) if 0 <= n <= d and d > 0 else None


def menu_entry(frame, task):
    """Call only after existing main-menu anchors are both matched."""
    region = (732, 587, 827, 618)
    # Decorative seams may split the detector's label. Use the bounding
    # evidence for position and an independent whole-line read for identity.
    items = _scan(frame, task, region)
    if (not 1 <= len(items) <= 4 or
            not _line(frame, task, region, '|'.join(sorted(HEADINGS)))):
        return None
    points = tuple(point for _, point in items)
    if (any(not (733 <= x <= 826 and 590 <= y <= 616) for x, y in points)
            or max(y for _, y in points)-min(y for _, y in points) > 6):
        return None
    point = (round((min(x for x, _ in points)+max(x for x, _ in points))/2),
             round(sum(y for _, y in points)/len(points)))
    return Target(ENTRY_KEY, point)


def read_phase(frame, task):
    if frame is None or frame.shape[:2] != (1080, 1920):
        return Snapshot()
    if (len([t for t, _ in _scan(frame, task, (93, 43, 318, 92)) if t in HEADINGS]) != 1
            or (_line(frame, task, (626, 143, 819, 180), '|'.join(sorted(EVENT_HEADERS))) is None)):
        return Snapshot()
    # The phase number and completion counter have separate circles in both
    # recorded layouts. Neither one alone authenticates the page.
    phase = _line(frame, task, (922, 145, 996, 230), r'([1-8])')
    counter = r'(\d{1,2})/(\d{1,2})'
    region = (828, 150, 898, 192)
    done = _ratio(_line(frame, task, region, counter, score_floor=.75))
    checked = _ratio(_line(frame, task, region, counter, score_floor=.75, contrast=True))
    if phase is None or done is None or done != checked:
        return Snapshot()
    current, maximum = done
    if maximum > 12:
        return Snapshot()
    targets, names = [Target(ESC, None)], []
    for cx in CARD_X:
        red = frame[419:456, cx+133:cx+169, :3]
        b, g, r = cv2.split(red)
        dot = int(((r > 170) & (g < 140) & (b < 130)).sum()) >= 85
        footer = frame[814:884, cx-95:cx+96, :3]
        bright = (footer.min(axis=2) > 175).mean() > .80
        if not (dot or bright):
            continue
        # A partial edge, loading frame, or unrelated red notification cannot
        # substitute for all three card-local checks.
        if dot != bright or current == maximum:
            return Snapshot()
        progress = _ratio(_line(frame, task, (cx-61, 431, cx+61, 498), r'(\d{1,3})/(\d{1,3})'))
        if progress is None or progress[0] != progress[1]:
            return Snapshot()
        labels = [point for t, point in _scan(frame, task, (cx-90, 818, cx+90, 875)) if t in CLAIM_LABELS]
        identity = ''.join(t for t, _ in _scan(frame, task, (cx-147, 516, cx+147, 610)))
        if len(labels) != 1 or len(identity) < 4 or identity in names:
            return Snapshot()
        if not names:
            targets.append(Target(CLAIM, labels[0]))
        names.append(identity)
    return Snapshot(PHASE, tuple(targets), (int(phase[1]), current, maximum, tuple(names)))


def event_verified(before, after):
    if (before.page != PHASE or after.page != PHASE
            or len(before.payload) != 4 or len(after.payload) != 4):
        return False
    phase, count, maximum, rows = before.payload
    new_phase, new_count, new_maximum, new_rows = after.payload
    return (bool(rows) and phase == new_phase and maximum == new_maximum
            and new_count == count+1 <= maximum and rows[0] not in new_rows
            and new_rows[:len(rows)-1] == rows[1:])


def run_phase(module, current, task, gateway, counts, stable, send, check):
    if current.page == HOME:
        send(current, ESC)
        current = stable(lambda v: v.page == MENU, budget=52)
    if current.page == MENU:
        if not current.target(ENTRY_KEY):
            send(current, ESC)
            current = stable(lambda v: v.page == HOME, budget=52)
            return module.result(ModuleStatus.SKIPPED_NO_WORK, counts, True,
                                 '未读到阶段计划入口，未领取。也可先手动打开阶段计划。')
        send(current, ENTRY_KEY)
        current = stable(lambda v: v.page == PHASE, budget=52)
    seen = set()
    for _ in range(current.payload[2]):
        if not current.target(CLAIM):
            break
        name = current.payload[3][0]
        if name in seen:
            break
        seen.add(name)
        before = current
        receipt = send(before, CLAIM, claim=True)
        if not receipt.dispatched or not receipt.token:
            raise RuntimeError('阶段计划提交记录缺失')
        current = stable(lambda v: event_verified(before, v)
                         or (v.page == OVERLAY and v.target(CLOSE) is not None), budget=44)
        if current.page == OVERLAY:
            send(current, CLOSE, continuation=receipt.token)
            current = stable(lambda v: event_verified(before, v), budget=44)
        check()
        gateway.journal.confirm(receipt.token, '同阶段、已完成数加 1，原可领卡消失')
        counts.verified += 1
        task.info_set('已核验阶段事件', counts.verified)
    send(current, ESC)
    current = stable(lambda v: v.page in (HOME, MENU), budget=52)
    if current.page == MENU:
        send(current, ESC)
        current = stable(lambda v: v.page == HOME, budget=52)
    return module.result(ModuleStatus.PARTIAL, counts, current.page == HOME,
                         f'当前阶段可见事件确认领取 {counts.verified} 项；阶段总奖励和切页暂未接入。')



class PhaseModule(RewardModule):
    module_id, title, config_key, order = 'phase', '阶段计划领取（实验）', '阶段计划领取（实验）', 60
    mode, page = 'phase', PHASE
    resume_pages = frozenset({PHASE})

    def __init__(self):
        super().__init__(Profile(execution_scope=PC))
        self.supports_menu = False
