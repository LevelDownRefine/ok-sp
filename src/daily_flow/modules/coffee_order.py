"""同帧选项与订单相似度。图标来自当前帧，不加载外部素材。"""
# Adapted from silverpalace-auto/coffee/coffee.py (cb9afc49), tile/scores/order.
# Copyright (c) 2026 Gloaming02 MIT — licenses/silverpalace-auto-MIT.txt
import cv2
import numpy as np

BEANS = ('fruit', 'wine', 'wood')
CUPS = ('small', 'medium', 'large')
EXTRAS = ('milk', 'ice', 'water', 'vanilla', 'nut', 'sugar', 'cream')


def scores(frame, extras):
    # 订单是选项的缩小版。每个格子独立搜索，避免相似颜色跨格匹配。
    result = []
    for j in range(6 + int(extras)):
        x, y = 1505 + 145 * (j % 3), 268 + 226 * (j // 3)
        tile = frame[y-53:y+53, x-51:x+51, :3]
        if tile.std() < 12:
            result.append([0.] * 4)
            continue
        icon = cv2.resize(tile, (77, 80), interpolation=cv2.INTER_AREA)[5:-5, 5:-5]
        matches = cv2.matchTemplate(frame[210:330, 146:567, :3], icon, cv2.TM_CCOEFF_NORMED)
        result.append([float(matches[:, i*101+2:i*101+40].max()) for i in range(4)])
    return np.array(result).T


def recipe(frame, find, extras):
    """模板优先。配料在第二步才能与实物对比，不把未知格当作空格。"""
    matrix = None
    items = []
    for i in range(4):
        x = 204 + 100*i
        group = BEANS if i == 0 else ((CUPS if i == 1 else ()) + EXTRAS)
        templates = (BEANS, CUPS, EXTRAS[:-1], ('cream',))[i]
        hits = [key for key in templates if key != 'ice' and
                find(key, x-49, 208, x+49, 340, .95 if key in EXTRAS[:-1] else .85)]
        if len(hits) > 1:
            return None
        if hits:
            key = hits[0]
        elif i and frame[244:306, x-31:x+31, :3].std() <= 15:
            continue
        else:
            if matrix is None:
                matrix = scores(frame, extras)
            row = matrix[i]
            best = int(row.argmax())
            # 榛果、焦糖的瓶身极相似；低分或近似并列时等下一帧。
            if row[best] >= (.72 if i else .69) and row[best]-np.partition(row, -2)[-2] >= .075:
                key = (EXTRAS if extras else BEANS + CUPS)[best]
                if key not in group:
                    return None
            elif not extras and i >= 2:
                key = '?'  # 仅在配料页重新辨认，不会作为点击目标
            else:
                return None
        if len(items) != i or (key != '?' and key in items):
            return None
        if key in ('vanilla', 'nut', 'sugar') and set(items).intersection(EXTRAS[3:6]):
            return None
        items.append(key)
    return tuple(items)
