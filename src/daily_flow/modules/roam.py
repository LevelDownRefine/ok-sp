"""只处理漫游页可见的满进度任务和亮起的足迹礼盒。"""
from src.daily import READY, TIERS, Word, _list_tasks, words_from_boxes
from src.daily_flow.modules.reward_ui import ROAM, Snapshot, Target
from src.daily_flow.modules.pc_ui import _red, page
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


def read_roam(frame, task, hit):
    import cv2

    def words(x, y, r, b, scale):
        crop = cv2.resize(frame[y:b, x:r], None, fx=scale, fy=scale)
        boxes = task.ocr(frame=crop, threshold=.80, log=False, screenshot=False)
        return [Word(w.text, (x+w.x*(r-x))/1920, (y+w.y*(b-y))/1080)
                for w in words_from_boxes(boxes, crop.shape[1], crop.shape[0])]

    totals = [int(w.text) for w in words(310, 754, 458, 863, 3)
              if w.text.isdecimal() and len(w.text) <= 3]
    if len(totals) != 1:
        return Snapshot()
    total = totals[0]
    rows = words(516, 285, 1645, 866, 1.1)
    claims = _claims(frame, rows, hit)
    if claims is None:
        return Snapshot()

    ready, done = [], []
    for level, y in zip(reversed(TIERS), (342, 429, 515, 601, 688)):
        region = (291, y-34, 365, y+34)
        dot = _red(frame, 352, y-21)
        tick = hit('gift_done', *region, threshold=.83)
        if dot and not tick and level <= total:
            if (frame[y-19:y+19, 309:347, :3].mean() < 132
                    or not any(hit(name, *region, threshold=.70)
                               for name in ('gift', 'gift_bright', 'lit1', 'lit2'))):
                return Snapshot()
            ready.append((level, y))
        elif tick and not dot and level <= total:
            done.append(level)
        elif dot or tick or level <= total or not hit('gift_locked', *region, threshold=.75):
            return Snapshot()
    targets = ()
    if claims:
        targets = (Target('roam_claim', claims[0][2]),)
    elif ready:
        targets = (Target('footprint_claim', (328, ready[0][1])),)
    payload = (total, tuple((n, v) for n, v, _ in claims), tuple(v for v, _ in ready), tuple(done))
    return page(ROAM, targets, payload)


class RoamModule(RewardModule):
    module_id, title, config_key, order = 'roam', '城中漫游/足迹', '城中漫游/足迹', 40
    mode, page = 'roam', ROAM

    @staticmethod
    def verified(before, after):
        if after.page != ROAM or len(after.payload) != 4:
            return False
        total, rows, gifts, done = before.payload
        new_total, new_rows, new_gifts, new_done = after.payload
        if rows:
            remaining = dict(new_rows)
            if any(name in remaining and remaining[name] != value for name, value in rows):
                return False
            removed = [row for row in rows if row[0] not in remaining]
            return (rows[0] in removed and total < new_total == total + sum(v for _, v in removed)
                    and set(done) == set(new_done) and set(gifts) <= set(new_gifts))
        return (bool(gifts) and not new_rows and total == new_total and gifts[0] in new_done
                and set(done) <= set(new_done) and set(new_gifts) < set(gifts)
                and set(new_gifts) | set(new_done) == set(gifts) | set(done))
