"""单轮地产任务。每次动作前切换等待状态，后续只能用新画面确认。"""
from src.estate import CITY, ESTATE, HOME, MENU, UNKNOWN, EstateSession, clock, delta, pair

ESC = 'Esc'
BONUS = '可获得奖励'
INCOME = '当前可领取'
# 只接受指定区域内唯一的 OCR 按钮。坐标来自归一化的客户区。
TARGETS = {CITY: (318, 552, 507, 623), '地产': (414, 556, 631, 619),
           BONUS: (82, 351, 163, 459), INCOME: (317, 96, 428, 129)}


def _accrual_ok(extra, rates, elapsed: float) -> bool:
    """核对点击至首次清零冷却之间，按每分钟速率与实际耗时可解释的自然新增量。"""
    if elapsed < 0 or elapsed > 10 + 1e-9 or not any(d > 0 for d in extra):
        return False
    fractional = 0
    for inc, rate in zip(extra, rates):
        if inc < 0:
            return False
        if rate <= 0:
            if inc != 0:
                return False
            continue
        whole = int((rate * elapsed + 1e-9) // 60)
        if inc > whole + 1:
            return False
        if inc > whole:
            fractional += 1
    return fractional <= 1


def button(action, boxes):
    x, y, r, b = TARGETS[action]
    points = [(round(a.x+a.width/2), round(a.y+a.height/2)) for a in boxes if a.name == action]
    found = [(i, j) for i, j in points if x < i < r and y < j < b]
    return found[0] if len(found) == 1 else None


class EstateRun:
    def __init__(self, now, stop_uncertain=False, allow_single_column_extra=None, *, income_status_only=False):
        self.session = EstateSession()
        self.stop_uncertain = stop_uncertain
        self.allow_single_column_extra = allow_single_column_extra
        self.income_status_only = income_status_only
        self.skipped_cooldown = False
        self.incomplete_evidence = False
        self.expected = HOME
        self.deadline = now + 30  # 首轮含 OCR 初始化
        self.returning = self.finished = self.home = False
        self.pending = None
        self.pending_since = None
        self.settled_at = None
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
        previous = self.session.last
        previous_time = self.session.last_time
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
        if (self.pending == INCOME and self.settled_at is None
                and view.page == ESTATE and view.amount == (0, 0)
                and not view.available and view.cooldown is not None and view.cooldown > 0):
            self.settled_at = now
        if self.expected == HOME and not self.returning and stable == MENU:
            self.expected = MENU
        if self.income_status_only and self.pending == INCOME:
            old = self.before
            if (old is not None and old.ready and old.stage is not None and previous is not None
                    and previous_time is not None and self.expected == ESTATE
                    and all(v.page == ESTATE and v.stage == old.stage and not v.available
                            and v.amount == (0, 0) and v.cooldown is not None and v.cooldown > 0
                            for v in (previous, view))
                    and 0 <= previous.cooldown - view.cooldown <= now - previous_time + 1.5):
                self.notes.append('普通收益已清零并进入冷却 ' + clock(view.cooldown) + '；未逐笔核对金额。')
                self.pending = self.pending_since = self.settled_at = None
                return self._leave(now)
            return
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
            self.pending = self.pending_since = self.settled_at = None
        elif self.pending == INCOME:
            old = self.before
            change = delta(old, view)
            extra = tuple(d - a for d, a in zip(change, old.amount)) if None not in change else ()
            if self.session.verified and change == old.amount:
                self.notes.append(self.session.receipt.rstrip('。') + ' ' + clock(view.cooldown))
            elif (self.stop_uncertain and self.allow_single_column_extra is not False
                    and self.session.before == old and any(old.amount)
                    and None not in change and view.amount == (0, 0) and not view.available
                    and old.rate == view.rate and old.stage == view.stage
                    and old.milestone == view.milestone and old.milestone_ready == view.milestone_ready
                    and previous is not None and previous.cooldown is not None
                    and view.cooldown is not None and 0 < view.cooldown < previous.cooldown
                    and self.pending_since is not None and self.settled_at is not None
                    and _accrual_ok(extra, old.rate, self.settled_at - self.pending_since)):
                detail = '一栏多 1' if sum(extra) == 1 else f'结算前新增 {pair(extra)}'
                self.notes.append(f'普通收益已清零，预览 {pair(old.amount)}，余额增量 {pair(change)}，'
                                  f'{detail}，冷却递减至 {clock(view.cooldown)}。')
            else:
                return
            self.pending = self.pending_since = self.settled_at = None
            return self._leave(now)
        elif view.milestone_ready is False:
            self.notes.append('里程碑未亮，跳过。')
        elif view.milestone_ready is None:
            self.incomplete_evidence = True
            self.notes.append('里程碑证据不足，跳过。')

        # 冷却只属于普通收益。已确认可领的里程碑单独核账。
        if view.cooldown is not None and not view.milestone_ready:
            self.skipped_cooldown = True
            self.notes.append('普通收益冷却 ' + clock(view.cooldown) + '，直接跳过。')
            return self._leave(now)
        if ((view.cooldown is None and not view.ready) or None in view.balance + view.amount + view.rate
                or view.stage is None):
            self.incomplete_evidence = True
            self.notes.append('收益或基线不完整，未提交。')
            return self._leave(now)
        self.before = view
        self.pending = BONUS if view.milestone_ready else INCOME
        self.pending_since = now
        self.settled_at = None
        return self._send(self.pending, ESTATE, now)

    def report(self, scope='独立窗口'):
        title = '已返回主界面' if self.home else '未确认返回主界面'
        return '\n'.join(['城市地产 · ' + scope, *self.notes, title])
