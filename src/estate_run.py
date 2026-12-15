"""单轮地产任务。每次动作前切换等待状态，后续只能用新画面确认。"""
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN, EstateSession, clock, delta, pair

ESC = 'Esc'
BONUS = '可获得奖励'
INCOME = '当前可领取'
# 只接受指定区域内唯一的 OCR 按钮。坐标来自归一化的客户区。
TARGETS = {CITY: (318, 552, 507, 623), '地产': (414, 556, 631, 619),
           BONUS: (82, 351, 163, 459), INCOME: (317, 96, 428, 129)}


def button(action, boxes):
    x, y, r, b = TARGETS[action]
    points = [(round(a.x+a.width/2), round(a.y+a.height/2)) for a in boxes if a.name == action]
    found = [(i, j) for i, j in points if x < i < r and y < j < b]
    return found[0] if len(found) == 1 else None


class EstateRun:
    def __init__(self, now, stop_uncertain=False):
        self.session = EstateSession()
        self.stop_uncertain = stop_uncertain
        self.expected = HOME
        self.deadline = now + 30  # 首轮含 OCR 初始化
        self.returning = self.finished = self.home = False
        self.pending = None
        self.before = None
        self.notes = []

    def _send(self, action, expected, now):
        self.expected = expected
        self.deadline = now + 10
        self.session.last = None
        return action

    def _leave(self, now):
        self.returning = True
        return self._send(ESC, CITY, now)

    def tick(self, view, now):
        if self.finished:
            return
        stable = self.session.feed(view, now).page
        if now >= self.deadline:
            if self.pending:
                self.notes.append(self.pending + '结果不明，停止领取，不再提交。')
                if self.stop_uncertain:
                    self.finished = True
                    return
                if stable == ESTATE and not self.returning:
                    return self._leave(now)
            self.finished = True
            self.notes.append('未确认' + self.expected + '，已停止。')
            return
        if self.expected == HOME and not self.returning and stable == MENU:
            self.expected = MENU
        if stable == UNKNOWN or stable != self.expected:
            return
        if self.returning:
            if stable == HOME:
                self.home = self.finished = True
                return
            return self._send(ESC, MENU if stable == CITY else HOME, now)
        if stable == HOME:
            return self._send(ESC, MENU, now)
        if stable == MENU:
            return self._send(CITY, CITY, now)
        if stable == CITY:
            return self._send('地产', ESTATE, now)

        if self.pending == BONUS:
            old = self.before
            if (view.milestone_ready is not False or view.milestone == old.milestone or
                    view.amount != old.amount or view.rate != old.rate or view.stage != old.stage or
                    delta(old, view) != old.milestone):
                return
            self.notes.append('里程碑已核验，余额增加 ' + pair(old.milestone))
            self.pending = None
        elif self.pending == INCOME:
            if not self.session.verified or delta(self.before, view) != self.before.amount:
                return
            self.notes.append(self.session.receipt.rstrip('。') + ' ' + clock(view.cooldown))
            self.pending = None
            return self._leave(now)
        elif view.milestone_ready is False:
            self.notes.append('里程碑未亮，跳过。')
        elif view.milestone_ready is None:
            self.notes.append('里程碑证据不足，跳过。')

        # 冷却只属于普通收益。已确认可领的里程碑单独核账。
        if view.cooldown is not None and not view.milestone_ready:
            self.notes.append('普通收益冷却 ' + clock(view.cooldown) + '，直接跳过。')
            return self._leave(now)
        if ((view.cooldown is None and not view.ready) or None in view.balance + view.amount + view.rate
                or view.stage is None):
            self.notes.append('收益或基线不完整，未提交。')
            return self._leave(now)
        self.before = view
        self.pending = BONUS if view.milestone_ready else INCOME
        return self._send(self.pending, ESTATE, now)

    def report(self, scope='独立窗口'):
        title = '已返回主界面' if self.home else '未确认返回主界面'
        return '\n'.join(['城市地产 · ' + scope, *self.notes, title])
