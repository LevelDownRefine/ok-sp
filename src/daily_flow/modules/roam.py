"""只处理漫游页可见的满进度任务和亮起的足迹礼盒。"""
from src.daily import READY, TIERS, Word, _list_tasks, words_from_boxes
from src.daily_flow.modules.reward_ui import ROAM, Snapshot, Target
from src.daily_flow.modules.pc_ui import _red, page
from src.daily_flow.modules.reward_cycle import RewardModule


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
    buttons = [w for w in rows if w.x > .75 and w.text == '领取']
    claims = []
    for button in sorted(buttons, key=lambda w: w.y):
        y = round(button.y*1080)
        if not 342 <= y <= 780:
            return Snapshot()
        band = [w for w in rows if abs(w.y-button.y) < .072]
        items = list(_list_tasks(band, ()))
        if len(items) != 1 or items[0].state != READY or '足迹 +' not in items[0].value:
            return Snapshot()
        p = hit('roam_claim', 1470, y-34, 1601, y+34, threshold=.82)
        if not p or frame[y-13:y+14, 1488:1503, :3].mean() < 163:
            return Snapshot()
        claims.append((items[0].name, int(items[0].value.split('+')[-1]), p))
    if not any(w.text.startswith('进度') for w in rows) or len({c[0] for c in claims}) != len(claims):
        return Snapshot()
    if not claims and (not any(w.x > .75 and w.text in ('前往', '进行中', '已领取') for w in rows)
                       or hit('roam_claim', 1470, 300, 1601, 823, threshold=.82)):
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
            removed = [row for row in rows if row not in new_rows]
            return (rows[0] in removed and total + sum(v for _, v in removed) == new_total
                    and set(done) == set(new_done) and set(gifts) <= set(new_gifts))
        return (bool(gifts) and not new_rows and total == new_total and gifts[0] in new_done
                and set(done) <= set(new_done) and set(new_gifts) < set(gifts)
                and set(new_gifts) | set(new_done) == set(gifts) | set(done))
