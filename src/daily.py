"""二测简中画面假设，参见 docs/daily.md。只描述同一帧中能相互印证的文字。"""
from dataclasses import dataclass
import re
from unicodedata import normalize

ROAM, TRAIN, ESTATE = '城中漫游', '历练', '城市地产'
TITLES = {'sp_roam': ROAM, 'sp_training': TRAIN, 'sp_estate': ESTATE}
CATEGORIES = {'日常筹备', '潜质探索', '行装整顿', '手法积累', '重案回顾'}
UNKNOWN = '未知'
RATIO = re.compile(r'(\d{1,4})/(\d{1,4})')
COLUMNS = (.326, .486, .646, .806)
TASK_NAMES = {'登录游戏', '完成1次重案回顾', '通关1次希尔伯特旅馆',
              '进行1次地产购买', '获取3个采集物', '开启1个宝箱', '使用任意1个消耗品'}


@dataclass(frozen=True)
class Word:
    text: str
    x: float
    y: float


@dataclass(frozen=True)
class Observation:
    page: str = UNKNOWN
    details: tuple[str, ...] = ()
    source: str = ''

    def report(self):
        if self.page == UNKNOWN:
            return '页面未知，证据不足或冲突。请核对截图、语言和布局。'
        return '\n'.join((f'{self.page} · {self.source}', *self.details,
                          '仅分析此帧。未判断整页完成、已领奖或刷新时间。'))


def words_from_boxes(boxes, width, height):
    for b in boxes or ():
        text = ''.join(normalize('NFKC', b.name or '').split())
        if text:
            yield Word(text, (b.x + b.width / 2) / width, (b.y + b.height / 2) / height)


def _ratio(text):
    match = RATIO.fullmatch(text)
    if match:
        n, total = map(int, match.groups())
        if 0 <= n <= total and total:
            return n, total


def _cards(words):
    for col, center in enumerate(COLUMNS, 1):
        column = [w for w in words if abs(w.x - center) < .074 and .115 < w.y < .96]
        starts = [w for w in column if w.text.startswith('进度')]
        for start in starts:
            if not .12 <= start.y <= .71 or sum(abs(w.y - start.y) < .31 for w in starts) != 1:
                continue
            digits = start.text[2:].lstrip(':')
            if not digits:
                parts = [w.text for w in column if w.x > start.x and abs(w.y - start.y) < .025
                         and RATIO.fullmatch(w.text)]
                if len(parts) != 1:
                    continue
                digits = parts[0]
            ratio = _ratio(digits)
            if not ratio:
                continue
            body = [w for w in column if abs(w.x - center) < .055]
            if not any(.125 < w.y - start.y < .215 and re.fullmatch(r'足迹(\+?\d+)?', w.text)
                       for w in body):
                continue
            labels = [w.text for w in body if .215 <= w.y - start.y <= .30
                      and w.text in {'领取', '前往', '进行中', '已领取'}]
            n, total = ratio
            state = UNKNOWN
            if labels == ['领取'] and n == total:
                state = '可领取'
            elif len(labels) == 1 and labels[0] in {'前往', '进行中'} and n < total:
                state = '未完成'
            names = [w.text for w in body if .025 < w.y - start.y < .125 and w.text in TASK_NAMES]
            name = f'{names[0]} · ' if len(names) == 1 else ''
            yield start.y, col, f'第{col}列 · {name}{n}/{total} · {state}'


def observe(boxes, width, height, matches=()):
    if width <= 0 or height <= 0:
        return Observation()
    words = list(words_from_boxes(boxes, width, height))
    if any(w.text == '获得物品' for w in words):
        return Observation()
    titles = {w.text.removeprefix('待办事项') for w in words if w.x < .24 and w.y < .14}
    anchors = set(matches)
    candidates = anchors | (titles & {*TITLES.values(), '城中记事'})
    if len(candidates) != 1:
        return Observation()
    page = candidates.pop()
    source = '模板 + OCR' if anchors else 'OCR'
    if page == ROAM and abs(width / height - 16 / 9) < .045:
        cards = sorted(_cards(words))
        if cards:
            details = tuple(f'{i}. {line}' for i, (_, _, line) in enumerate(cards, 1))
            return Observation(page, details, source)
    if page == TRAIN:
        menu = {w.text for w in words if w.x < .25 and .14 < w.y < .94} & CATEGORIES
        if len(menu) < 2:
            return Observation()
        header = [w for w in words if .2 < w.x < .8 and .08 < w.y < .23]
        prefix = '本日剩余收取奖励次数'
        values = []
        for w in header:
            if w.text.startswith(prefix):
                digits = w.text[len(prefix):].lstrip(':')
                if digits:
                    values.append(_ratio(digits))
                else:
                    values.extend(_ratio(p.text) for p in header if w.x < p.x < w.x + .22
                                  and abs(p.y - w.y) < .025 and RATIO.fullmatch(p.text))
        detail = '本日剩余收取奖励次数未知'
        if len(values) == 1 and values[0]:
            n, total = values[0]
            detail = f'本日剩余收取奖励次数 {n}/{total}'
        return Observation(page, (detail,), source)
    if page == ESTATE and any(w.text == '里程碑' for w in words):
        waiting = any('后可领取收益' in w.text for w in words if w.x < .45 and w.y < .4)
        return Observation(page, ('收益仍在等待' if waiting else '收益状态未知',), source)
    return Observation()
