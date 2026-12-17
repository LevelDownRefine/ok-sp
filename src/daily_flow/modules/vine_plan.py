"""红藤任务和纯策略之间的转换。单局状态只在核实回执后更新。

选牌检查与成长逻辑移植自 silverpalace-auto/pilot.py，cb9afc49。
Copyright (c) 2026 Gloaming02 · MIT · licenses/silverpalace-auto-MIT.txt
"""
from collections import Counter
import re

from src.daily_flow.modules.vine_rules import MASKED, RANKS, choose
from src.daily_flow.vine_engine import advise, market, planner, strategy

SUIT = {'Y': 'M', 'R': 'R', 'B': 'S', 'G': 'F'}


def convert(card):
    return card[0].upper() + SUIT[card[1]]


def read_scores(text):
    m = re.fullmatch(r'我方[:：]?([0-9]{1,8})对方[:：]?([0-9]{3,8})', text)
    if m and int(m[2]) >= 100:
        return int(m[1]), int(m[2])


def read_round(text):
    m = re.fullmatch(r'回合([1-9]\d?)[/／]([1-9]\d?)', text)
    if m and int(m[1]) <= int(m[2]):
        return f'{m[1]}/{m[2]}'


def check_action(action, idx, size, discards):
    if (action not in ('play', 'discard') or not 1 <= len(idx) <= 5
            or any(type(i) is not int or not 1 <= i <= size for i in idx)
            or len(set(idx)) != len(idx) or (action == 'discard' and discards < 1)):
        raise ValueError('红藤策略返回了无效动作，未选牌')


class Strategy:
    def __init__(self):
        self.knowers = []
        self.seen = []
        self.played = Counter()
        self.round = None
        self.money = None

    def decide(self, cards, discards, plays, needed, levels):
        # 有遮蔽牌时牌池和位置不完整，保留原有可见牌策略。
        if MASKED in cards or needed is None:
            return choose(cards, discards, plays, needed, levels)
        if (not 1 <= plays <= 4 or not 0 <= discards <= 4 or needed <= 0
                or len(cards) not in (8, 9) or len(set(cards)) != len(cards)
                or any(len(c) != 2 or c[0] not in RANKS or c[1] not in SUIT for c in cards)):
            raise ValueError('手牌、比分或次数异常')
        hand = list(map(convert, cards))
        st = dict(plays=plays, disc=discards, last_play=plays == 1, levels=levels,
                  knowers=self.knowers, seen=self.seen, money=self.money, cur_round=self.round)
        # 在实机证明平分也能赢之前，沿用本地严格大于目标的规则。
        action, indices, best = planner.choose(hand, st, needed + 1)
        check_action(action, indices, len(hand), discards)
        selected = tuple(sorted(i - 1 for i in indices))
        return action, selected, best['牌型'], best['分数']

    def receipt(self, hand, levels):
        picked = [hand['cards'][i] for i in hand['choice']]
        if MASKED in picked:
            raise ValueError('不能提交遮蔽牌')
        cards = list(map(convert, picked))
        self.seen.extend(cards)
        if hand['action'] == 'play':
            result = advise.evaluate(cards, dict(knowers=self.knowers, levels=levels,
                                     enhanced=True, last_play=hand['plays'] == 1),
                                     discards=hand['discards'])
            self.played[result['牌型']] += 1
            pair, five = result['牌型'] in strategy.PAIR, len(result['计分牌']) == 5
            for k in self.knowers:
                if k['name'] == '双射之冠' and pair:
                    k['red'] = k.get('red', 0) + 8
                if k['name'] == '饱和集' and five:
                    k['red'] = k.get('red', 0) + 4

    def won_round(self, discards):
        if discards >= 3:
            for k in self.knowers:
                if k['name'] == '苦修':
                    k['mult'] = round(k.get('mult', 1) + .3, 2)

    def rate(self, offer):
        slots = 5
        if offer.category == 'white':
            if type(offer.owned) is not int or not 0 <= offer.owned < 5:
                return None
            # 中途接手时库存可多于已核实的知情者，不能虚增空位。
            slots -= max(0, offer.owned - len(self.knowers))
        st = dict(knowers=self.knowers, slots=slots, played=self.played, cur_round=self.round)
        return market.rate(st, offer.name, offer.description)

    def prefer(self, offers):
        rows = []
        fallback = []
        for offer in offers:
            if offer.category == 'red':
                fallback.append(offer)
                continue
            rated = self.rate(offer)
            if not rated:
                if offer.category == 'upgrade':
                    fallback.append(offer)
                continue
            weight, rec = rated
            if bool(rec) != (offer.category == 'white'):
                continue
            if not rec and market.LAGER[offer.name] != (offer.kind, *offer.delta):
                continue
            if market.affordable(weight, offer.price, offer.clues, rec, offer.owned is not None):
                rows.append((weight, offer.name, offer))
        if rows:
            main = market.select_lagers({'played': self.played}, rows)
            return max(main or rows, key=lambda row: row[0])[2]
        return fallback[0] if fallback else None

    def bought(self, offer):
        self.money = offer.clues - offer.price
        if offer.category == 'white':
            rated = self.rate(offer)
            if rated and rated[1]:
                self.knowers.append(rated[1])
