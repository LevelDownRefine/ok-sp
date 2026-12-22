"""地产点击范围、领取确认和单轮报告。"""
from dataclasses import dataclass, field

from src.estate import CITY, ESTATE, HOME, MENU, View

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
NEXT_PAGE = {ESTATE: CITY, CITY: MENU, MENU: HOME}
TAKEOVER = '接手提示：请手动关闭弹窗或等待加载结束，返回主界面后再运行。'

# 只接受指定区域内唯一的模板按钮。坐标来自归一化的客户区。
TARGETS = {CITY: (318, 552, 507, 623), '地产': (414, 556, 631, 619),
           BONUS: (82, 351, 163, 459), INCOME: (317, 96, 428, 129)}


def button(action, boxes):
    x, y, r, b = TARGETS[action]
    points = [(round(a.x+a.width/2), round(a.y+a.height/2)) for a in boxes if a.name == action]
    found = [(i, j) for i, j in points if x < i < r and y < j < b]
    return found[0] if len(found) == 1 else None


def rejection(logs):
    """取 inspect 日志里本帧的拒绝分类；已识别或无分类时返回 None。"""
    found = [t[len(REJECT):] for t in logs or () if isinstance(t, str) and t.startswith(REJECT)]
    return found[-1] if found and found[-1] in REASONS else None


@dataclass
class EstateRun:
    """本轮的领取结果与报告，不保存导航步骤。"""
    home: bool = False
    return_only: bool = False
    incomplete_evidence: bool = False
    skipped_cooldown: bool = False
    notes: list[str] = field(default_factory=list)
    diagnostic: str = ''

    def report(self, scope):
        title = '已返回主界面' if self.home else '未确认返回主界面'
        return '\n'.join(['城市地产 · ' + scope, *self.notes, title])
