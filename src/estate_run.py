"""地产点击范围、到账核验和单轮报告。"""
from dataclasses import dataclass, field

from src.estate import CITY, ESTATE, HOME, MENU, View, clock, delta, pair

ESC = 'Esc'
BONUS = '可获得奖励'
INCOME = '当前可领取'
# 识别拒绝分类（#79）。estate_reader.inspect 在日志里写 REJECT + 分类，只记分类，不记原文或画面。
REJECT = '未确认 · '
# #90 把原「标题/冲突」拆为标题证据缺失、仍在城中动向但入口缺失、其他页面标志冲突。
TITLE_MISSING, ENTRY_MISSING, MARKER = '标题证据缺失', '仍在城中动向但入口缺失', '其他页面标志冲突'
DIM, INCOME_STATE, CONFLICT, MILESTONE, PLAN, RATE, FRAME = (
    '暗场或收益动画', '可领取/冷却', '可领取/冷却冲突', '里程碑', '计划阶段', '速率证据不足', '画面比例')
REASONS = (TITLE_MISSING, ENTRY_MISSING, MARKER, DIM, INCOME_STATE, CONFLICT, MILESTONE, PLAN, RATE, FRAME)
# 标题已确认、未变暗且无收益动画，只是局部读数不全：确认在地产页，但不得领取。
# 可领取与冷却同时出现属于冲突，不在其中：只读等待，到时限停止输入。
PAGE_CONFIRMED = frozenset({INCOME_STATE, MILESTONE, PLAN, RATE})
# 已确认地产页、读数不全时的占位。inspect 的地产读数总带可领取或冷却，不会等于它。
PARTIAL = View(ESTATE)
PARTIAL_FRAMES, PARTIAL_SECONDS = 6, 4.0  # 已到地产但读数不全时的只读复核上限
ENTRY_SECONDS, ENTRY_TOTAL = 10, 25
# 互斥标志连续两帧以上（稳定冲突）时不追加复核：到 10 秒即停止输入。单帧过渡不算。
STOP_REASONS = frozenset({MARKER, CONFLICT})
NEXT_PAGE = {ESTATE: CITY, CITY: MENU, MENU: HOME}
TAKEOVER = '接手提示：请手动关闭弹窗或等待加载结束，返回主界面后再运行。'

# 只接受指定区域内唯一的模板按钮。坐标来自归一化的客户区。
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


def rejection(logs):
    """取 inspect 日志里本帧的拒绝分类；已识别或无分类时返回 None。"""
    found = [t[len(REJECT):] for t in logs or () if isinstance(t, str) and t.startswith(REJECT)]
    return found[-1] if found and found[-1] in REASONS else None


def receipt(action, before, after, previous, elapsed, *, status_only=False, allow_accrual=False):
    """只核验已发出的领取。返回说明表示成功，证据不足时继续读帧。"""
    if after.page != ESTATE or after.stage != before.stage:
        return
    change = delta(before, after)
    if action == BONUS:
        if (after.milestone_ready is False and after.milestone != before.milestone
                and after.amount == before.amount and after.rate == before.rate
                and change == before.milestone):
            return '里程碑已核验，余额增加 ' + pair(before.milestone)
        return
    if after.amount != (0, 0) or after.available or not after.cooldown:
        return
    cd = clock(after.cooldown)
    if status_only:
        return f'普通收益已清零并进入冷却 {cd}；未逐笔核对金额。'
    if before.rate != after.rate or None in change:
        return
    if change == before.amount:
        return f'普通收益 {pair(before.amount)} 清零，余额增量与收益一致，进入冷却 {cd}'
    extra = tuple(d-a for d, a in zip(change, before.amount))
    if (allow_accrual and after.milestone == before.milestone
            and after.milestone_ready == before.milestone_ready
            and previous.cooldown and after.cooldown < previous.cooldown
            and _accrual_ok(extra, before.rate, elapsed)):
        detail = '一栏多 1' if sum(extra) == 1 else f'结算前新增 {pair(extra)}'
        return f'普通收益已清零，预览 {pair(before.amount)}，余额增量 {pair(change)}，{detail}，冷却递减至 {cd}。'


@dataclass
class EstateRun:
    """本轮的核验选项与报告，不保存导航步骤。"""
    allow_accrual: bool = False
    income_status_only: bool = False
    home: bool = False
    return_only: bool = False
    incomplete_evidence: bool = False
    skipped_cooldown: bool = False
    notes: list[str] = field(default_factory=list)
    diagnostic: str = ''

    def report(self, scope):
        title = '已返回主界面' if self.home else '未确认返回主界面'
        return '\n'.join(['城市地产 · ' + scope, *self.notes, title])
