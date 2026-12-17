from collections import Counter
from itertools import combinations

RANKS = '23456789tjqka'
# 国服《红藤》录像 270 秒，1 级「传闻 × 可信度」，不含知情者等加成。
VALUES = {
    '族中秘闻': (100, 10), '四家族': (80, 8), '三二互证': (60, 6),
    '同族': (50, 6), '连环': (40, 4), '三方': (40, 3),
    '双发': (40, 2), '成对': (30, 2), '散证': (10, 1),
}

def score(cards):
    """返回牌型、估分和参与计分的牌索引。A 只按高位参与顺子。"""
    if (not 1 <= len(cards) <= 5 or len(set(cards)) != len(cards)
            or any(len(c) != 2 or c[0] not in RANKS or c[1] not in 'RYGB' for c in cards)):
        raise ValueError('牌组不合法')
    ranks = [RANKS.index(c[0])+2 for c in cards]
    freq = Counter(ranks)
    flush = len(cards) == 5 and len({c[1] for c in cards}) == 1
    straight = len(freq) == 5 and max(freq)-min(freq) == 4
    if straight and flush:
        kind = '族中秘闻'
    elif 4 in freq.values():
        kind = '四家族'
    elif sorted(freq.values()) == [2, 3]:
        kind = '三二互证'
    elif flush:
        kind = '同族'
    elif straight:
        kind = '连环'
    elif 3 in freq.values():
        kind = '三方'
    elif list(freq.values()).count(2) == 2:
        kind = '双发'
    elif 2 in freq.values():
        kind = '成对'
    else:
        kind = '散证'
    if kind == '散证':
        indices = (ranks.index(max(ranks)),)
    elif kind in ('三方', '四家族', '双发', '成对'):
        indices = tuple(i for i, n in enumerate(ranks) if freq[n] > 1)
    else:
        indices = tuple(range(len(cards)))
    base, multiplier = VALUES[kind]
    # 录像 56.8、88、164、250 秒的 210、356、240、21 与此估算一致。
    return kind, (base + sum(11 if ranks[i] == 14 else min(ranks[i], 10)
                             for i in indices))*multiplier, indices


def choose(cards, discards, plays, needed=None):
    """8 选 5 覆盖所有可附带不计分牌的组合，优先刚好够分时直接打出。"""
    if len(cards) != 8 or len(set(cards)) != 8 or not 1 <= plays <= 4 or not 0 <= discards <= 4:
        raise ValueError('手牌或剩余次数异常')
    options = []
    for ix in combinations(range(8), 5):
        kind, value, counted = score([cards[i] for i in ix])
        options.append((value, kind, tuple(ix[i] for i in counted)))
    value, kind, keep = max(options, key=lambda a: a[0])
    if not discards or value >= 180 or (needed is not None and value > needed):
        return 'play', keep, kind, value
    # 小牌先留四张同花或四张近顺，剩余留对子、高牌。永不购买或刷新。
    groups = []
    for suit in {c[1] for c in cards}:
        same = tuple(i for i, c in enumerate(cards) if c[1] == suit)
        if len(same) == 4:
            groups.append((2, same))
    for high in range(14, 5, -1):
        run = {}
        for i, c in enumerate(cards):
            rank = RANKS.index(c[0])+2
            if high-4 <= rank <= high:
                run.setdefault(rank, i)
        if len(run) == 4:
            groups.append((1, tuple(run.values())))
    if groups and kind != '三方':
        keep = max(groups, key=lambda g: g[0])[1]
    toss = sorted((i for i in range(8) if i not in keep), key=lambda i: RANKS.index(cards[i][0]))[:5]
    return 'discard', tuple(sorted(toss)), kind, value
