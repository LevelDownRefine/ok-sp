"""一次手动翻页巡检。只在本次运行保留各页最后一次稳定读数。"""
from dataclasses import replace

from src.daily import ESTATE, ROAM, TRAIN, UNKNOWN, Observation
from src.rewards import MAIL, SETTLE, SIGNS

ORDER = (ESTATE, ROAM, *SIGNS, MAIL, TRAIN, SETTLE)
ROUND = '本轮巡检'


class DailyRound:
    def __init__(self):
        self.previous = None
        self.pages = {}

    def add(self, result):
        if result.page not in ORDER:
            self.previous = None
            return
        key = result.page
        if self.previous == result:
            self.pages[key] = result
        elif key in self.pages and self.pages[key] != result:
            # 本页发生了变化。不能继续展示之前的待领取提示。
            del self.pages[key]
        self.previous = result

    def summary(self):
        missing = [p for p in ORDER if p not in self.pages]
        if not self.pages:
            return Observation(UNKNOWN, note='本轮没有连续两次一致的页面。请停留片刻再试。')
        rows = tuple(replace(item, name=f'{page} · {item.name}')
                     for page in ORDER if page in self.pages for item in self.pages[page].items)
        note = '未确认 ' + '、'.join(missing) if missing else '全部页面均有稳定读数'
        return Observation(ROUND, rows, f'{len(self.pages)} 页', note)
