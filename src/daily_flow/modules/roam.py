"""只处理漫游页可见的满进度任务和亮起的足迹礼盒。"""
from src.daily import DONE, READY, TIERS, TODO, Word, _list_tasks, words_from_boxes
from src.daily_flow.modules.reward_ui import ROAM, Snapshot, Target
from src.daily_flow.modules.pc_ui import TODO_TRAINING, _red, page
from src.daily_flow.modules.reward_cycle import RewardModule


def _claims(frame, rows, hit):
    # 以实际进度行为基准寻找按钮。模板给出点击位置，OCR 负责名称、进度和足迹。
    progress = [w for w in rows if w.x < .56 and w.text.startswith('进度')]
    if not progress:
        return None
    claims = []
    for row in sorted(progress, key=lambda w: w.y):
        anchor = round(row.y*1080)
        p = hit('roam_claim', 1470, anchor-76, 1601, anchor-8, threshold=.82)
        if not p:
            continue
        x, y = p
        if not 342 <= y <= 780 or frame[y-13:y+14, 1488:1503, :3].mean() < 163:
            return None
        band = [w for w in rows if abs(w.y-y/1080) < .072]
        marks = (Word('sp_claim', x/1920, y/1080),)
        items = list(_list_tasks(band, marks))
        if len(items) != 1 or items[0].state != READY or '足迹 +' not in items[0].value:
            return None
        points = int(items[0].value.split('+')[-1])
        if points <= 0:
            return None
        claims.append((items[0].name, points, p))
    if len({c[0] for c in claims}) != len(claims):
        return None
    # OCR 单独读到的按钮不能提交，也不能把漏匹配的行当成无任务。
    for w in rows:
        if w.x > .75 and w.text == '领取' and not any(abs(w.y*1080-p[1]) <= 24 for _, _, p in claims):
            return None
    if not claims and (not any(w.x > .75 and w.text in ('前往', '进行中', '已领取') for w in rows)
                       or hit('roam_claim', 1470, 300, 1601, 823, threshold=.82)):
        return None
    return claims


def _footprint_total(frame, task):
    # 与地产数字一样直接识别单行。NPU 固定尺寸的文本检测会漏掉细体 0、20、100。
    crop = frame[776:855, 315:443, :3]
    rows = task.executor.ocr_lib('default').ocr(crop, det=False)[0]
    if not rows or len(rows) != 1:
        return None
    text, score = rows[0]
    if score >= .90 and text.isascii() and text.isdecimal() and len(text) <= 3:
        return int(text)
    return None


def read_roam(frame, task, hit):
    import cv2

    def uncertain(reason):
        task.info_set('漫游复核', reason)
        return Snapshot()

    def words(x, y, r, b, scale):
        crop = cv2.resize(frame[y:b, x:r], None, fx=scale, fy=scale)
        boxes = task.ocr(frame=crop, threshold=.80, log=False, screenshot=False)
        return [Word(w.text, (x+w.x*(r-x))/1920, (y+w.y*(b-y))/1080)
                for w in words_from_boxes(boxes, crop.shape[1], crop.shape[0])]

    total = _footprint_total(frame, task)
    if total is None:
        return uncertain('足迹总数未读清')
    rows = words(516, 285, 1645, 866, 1.1)
    claims = _claims(frame, rows, hit)
    if claims is None:
        return uncertain(f'足迹 {total}，任务进度、奖励或按钮未确认')

    ready, done = [], []
    for level, y in zip(reversed(TIERS), (342, 429, 515, 601, 688)):
        region = (291, y-34, 365, y+34)
        dot = _red(frame, 352, y-21)
        tick = hit('gift_done', *region, threshold=.83)
        if dot and not tick and level <= total:
            if (frame[y-19:y+19, 309:347, :3].mean() < 132
                    or not any(hit(name, *region, threshold=.70)
                               for name in ('gift', 'gift_bright', 'lit1', 'lit2'))):
                return uncertain(f'足迹 {total}，{level} 档礼盒亮度或图标未确认')
            ready.append((level, y))
        elif tick and not dot and level <= total:
            done.append(level)
        elif dot or tick or level <= total or not hit('gift_locked', *region, threshold=.75):
            return uncertain(f'足迹 {total}，{level} 档状态未确认')
    targets = ()
    if claims:
        targets = (Target('roam_claim', claims[0][2]),)
    elif ready:
        targets = (Target('footprint_claim', (328, ready[0][1])),)
    payload = (total, tuple((n, v) for n, v, _ in claims), tuple(v for v, _ in ready), tuple(done))
    if len(done) == len(TIERS):
        # 五档均已勾选时仍可能有任务可领。保留同帧可见行，核对领取后列表的变化。
        marks = [Word('sp_claim', x/1920, y/1080) for _, _, (x, y) in claims]
        payload += (tuple(_list_tasks(rows, marks)),)
    return page(ROAM, targets, payload)


def _full_receipt(before, after):
    if len(before) != 5 or len(after) != 5:
        return False
    total, rows, gifts, done, old = before
    new_total, remaining, new_gifts, new_done, new = after
    count = len(rows) - len(remaining)
    if (total != new_total or total < max(TIERS) or gifts or new_gifts
            or set(done) != set(TIERS) or done != new_done or count <= 0
            or remaining != rows[count:] or not new):
        return False
    removed = {name for name, _ in rows[:count]}
    if removed <= {item.name for item in new if item.state == DONE}:
        return True
    # 无分数增量时，单凭按钮消失不能确认。原列表中紧随已领行的任务必须移到首行。
    return (len(old) > count and tuple(item.name for item in old[:count]) == tuple(n for n, _ in rows[:count])
            and all(item.state == READY for item in old[:count])
            and not any(item.name in removed for item in new)
            and old[count] == new[0] and new[0].state in (TODO, READY))


class RoamModule(RewardModule):
    module_id, title, config_key, order = 'roam', '城中漫游/足迹', '城中漫游/足迹', 40
    mode, page = 'roam', ROAM
    resume_pages = frozenset({ROAM, TODO_TRAINING})

    @staticmethod
    def verified(before, after):
        if before.page != ROAM or after.page != ROAM or any(len(v.payload) not in (4, 5) for v in (before, after)):
            return False
        total, rows, gifts, done = before.payload[:4]
        new_total, new_rows, new_gifts, new_done = after.payload[:4]
        if (len(dict(new_rows)) != len(new_rows) or len(dict(rows)) != len(rows)
                or set(new_gifts) & set(new_done) or set(gifts) & set(done)):
            return False
        if rows:
            if new_total == total:
                return _full_receipt(before.payload, after.payload)
            remaining = dict(new_rows)
            if any(name in remaining and remaining[name] != value for name, value in rows):
                return False
            removed = [row for row in rows if row[0] not in remaining]
            return (rows[0] in removed and total < new_total == total + sum(v for _, v in removed)
                    and set(done) == set(new_done) and set(gifts) <= set(new_gifts))
        return (bool(gifts) and not new_rows and total == new_total and gifts[0] in new_done
                and set(done) <= set(new_done) and set(new_gifts) < set(gifts)
                and set(new_gifts) | set(new_done) == set(gifts) | set(done))
