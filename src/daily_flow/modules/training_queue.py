"""独立「自动历练」的多目标队列：按顺序执行，各项共用一个本轮预算。

只做编排。识别、导航、战斗、领取回执和余额核对都复用 training_run / training_nav / training_return，
不另写识别。未配置队列（键缺失或空列表）时独立入口沿用原单目标流程。
"""
from dataclasses import dataclass, field, replace
from types import SimpleNamespace

from src.daily_flow.modules import training_return, training_run
from src.daily_flow.modules.training_catalog import GROUPS
from src.daily_flow.modules.training_run import (
    ALLOW, RATE, RUNS, CostEstimate, RunPolicy, TrainingReceipt, TrainingSkip, authorized, cost)
from src.daily_flow.modules.training_targets import TARGET

QUEUE = '历练队列（留空则只打上方所选副本）'
PLAN = '历练队列计划'
RESULT = '历练队列结果'
PROGRESS = '历练队列进度'
MAX_ITEMS = 8
MAX_ROUNDS = 8  # 与「连续挑战上限」相同


def label(group, target, rounds):
    return f'{group} · {target} · {rounds} 场'


# 原生列表编辑器只能从这些选项中添加，避免手写格式；重案回顾需编队，不进入队列。
OPTIONS = {label(group, target, rounds): (group, target, rounds)
           for group, names in GROUPS.items() if group != '重案回顾'
           for target in names for rounds in range(1, MAX_ROUNDS+1)}


class QueueError(ValueError):
    """队列设置无法唯一解析。任务不做任何输入。"""


@dataclass(frozen=True)
class QueueItem:
    group: str
    target: str
    rounds: int

    def text(self):
        return f'{self.group}·{self.target}'


def configure(task):
    task.default_config[QUEUE] = []
    task.config_type[QUEUE] = {'options_available': list(OPTIONS), 'allow_duplication': True}
    if hasattr(task, 'config_description'):
        task.config_description[QUEUE] = (
            f'可选。点「修改」从列表添加「分类 · 副本 · 场数」，可删除和上移下移，最多 {MAX_ITEMS} 项。'
            '留空时只打上方所选副本，行为与原来相同。填写后按顺序执行，忽略上方副本和「连续挑战上限」；'
            '倍率、授权、本轮精力预算和预留精力对整个队列共用，切换副本不重置预算，预算不足一场时不再开新场。'
            '每项都从历练列表核对目标名称和「快速移动」直达按钮，只有前往、追踪或最近图钉提示时跳过该项；'
            '入场前不可用且确认回到大世界或主菜单后才继续下一项。领取结果不明、失焦或手动停止时整个队列停止，不重复领取。'
            '总超时按每项分别计算。')


def read(config):
    """返回队列项；未配置返回空元组。任何无法唯一解析的值都给出原因，不猜测。"""
    if QUEUE not in config:
        return ()
    value = config[QUEUE]
    if not isinstance(value, list):
        raise QueueError('历练队列设置无效（应为列表），请在设置中重新编辑')
    if len(value) > MAX_ITEMS:
        raise QueueError(f'历练队列最多 {MAX_ITEMS} 项，当前 {len(value)} 项')
    items = []
    for index, entry in enumerate(value, 1):
        if not isinstance(entry, str) or entry not in OPTIONS:
            shown = entry if isinstance(entry, str) and len(entry) <= 30 else type(entry).__name__
            raise QueueError(f'历练队列第 {index} 项无法识别（{shown}），请删除后从选项中重新添加')
        items.append(QueueItem(*OPTIONS[entry]))
    return tuple(items)


def policy(config, items):
    """整个队列共用的策略：runs 为各项场数之和，预算与预留按原规则校验。"""
    holder = SimpleNamespace(config=config)
    if not authorized(holder):
        raise TrainingSkip(f'历练队列需先选择领取倍率并开启「{ALLOW}」，未执行')
    total = sum(item.rounds for item in items)
    # 借用原校验：总场数 1 时预算可填 0（按单场费用计），多场须填写总预算。
    probe = SimpleNamespace(config={**config, RUNS: 1 if total == 1 else 2})
    return replace(RunPolicy.read(probe), runs=total)


def allotment(base, items):
    """按顺序把共用预算分给各项，返回每项最多付费场数（不含余额与预留，运行时再按读数限制）。"""
    left, counts = base.budget, []
    for item in items:
        count = 0
        while count < item.rounds and (count+1)*base.cost <= left:
            count += 1
        counts.append(count)
        left -= count*base.cost
    return counts


@dataclass(frozen=True)
class QueueEstimate:
    items: tuple = ()
    counts: tuple = ()
    base: CostEstimate | None = None
    reason: str | None = None

    def text(self):
        if self.reason:
            return f'不消耗精力：{self.reason}'
        return f'队列 {len(self.items)} 项 · ' + self.base.text()

    def plan_text(self):
        return '；'.join(f'{index}. {item.text()} 计划 {item.rounds} 场，预计最多 {count} 场'
                        for index, (item, count) in enumerate(zip(self.items, self.counts), 1))


def estimate(config):
    """运行前展示的计划和消耗上限；只读配置。未配置队列返回 None。"""
    try:
        items = read(config)
    except QueueError as error:
        return QueueEstimate(reason=str(error))
    if not items:
        return None
    try:
        base = policy(config, items)
    except TrainingSkip as error:
        return QueueEstimate(items, reason=str(error))
    counts = tuple(allotment(base, items))
    if not sum(counts):
        return QueueEstimate(items, counts, reason='本轮精力预算低于单场费用，不入场')
    total = sum(counts)
    return QueueEstimate(items, counts, CostEstimate(
        config.get(RATE), base.cost, base.runs, base.budget, total, total*base.cost, reserve=base.reserve))


@dataclass
class ItemResult:
    item: QueueItem
    receipt: TrainingReceipt = field(default_factory=TrainingReceipt)
    status: str = 'pending'  # pending / done / skipped / stopped
    note: str = ''

    @property
    def verified(self):
        return sum(r.verified for r in self.receipt.rounds)

    def text(self, index):
        head = f'{index}. {self.item.text()}'
        if self.status == 'pending':
            return f'{head}：未开始'
        if self.status == 'skipped':
            return f'{head}：未入场，已跳过（{self.note}）'
        line = f'{head}：已核验 {self.verified}/{self.item.rounds} 场'
        return line if self.status == 'done' else f'{line}，停止：{self.note}'


@dataclass
class QueueReport:
    items: list
    stop: str | None = None

    @classmethod
    def of(cls, items):
        return cls([ItemResult(item) for item in items])

    @property
    def planned(self):
        return sum(entry.item.rounds for entry in self.items)

    @property
    def verified(self):
        return sum(entry.verified for entry in self.items)

    def paid(self):
        # 已提交即计入预算（结果不明时队列已停止），与原 run_rounds 的场数口径一致。
        return sum(r.submitted for entry in self.items for r in entry.receipt.rounds)

    def text(self):
        return '\n'.join(entry.text(index) for index, entry in enumerate(self.items, 1))


def _done(entry, journal):
    rounds = [r for r in entry.receipt.rounds if r.entered or r.submitted]
    return (not journal.has_pending() and len(rounds) == entry.item.rounds
            and all(r.submitted and r.verified and r.exited and r.energy_before is not None for r in rounds))


def run_queue(task, native, lease, journal, items, report, *, prepare):
    """逐项执行。只有上一项全部场次已核验并退出，或入场前跳过且已确认回到安全页面，才开始下一项。"""
    rate = cost(task)
    base = policy(task.config, items)

    def settings():
        try:
            same = read(task.config) == items and policy(task.config, items) == base
        except (QueueError, TrainingSkip):
            same = False
        if not same or cost(task) != rate:
            raise RuntimeError('历练队列、倍率、授权、预算或预留精力变化，本轮停止')

    gateway = SimpleNamespace(journal=journal, expired=lambda: False)  # 返回自带 8 秒上限
    previous = None  # 上一项已完成时的 ItemResult；跳过或未执行时为 None
    balance = None   # 最近一场核验后的预计余额（入场前余额减本场费用）；跳过不改变
    for index, entry in enumerate(report.items):
        item = entry.item
        task.info_set(PROGRESS, f'第 {index+1}/{len(items)} 项：{item.text()} {item.rounds} 场')
        task.info_set(TARGET, item.target)
        if journal.has_pending():
            report.stop = '有待核验的领取记录，队列停止'
            break
        left = base.budget - report.paid()*base.cost
        current = RunPolicy(base.cost, item.rounds, left, base.reserve)
        if not current.allows(0):
            report.stop = f'本轮预算剩余 {left}，不足一场 {base.cost}，第 {index+1} 项起未开始'
            break
        # 预计值只用来停止；继续时仍以下一场入场前的实际读数为准。
        if balance is not None and not current.keeps_reserve(balance):
            report.stop = (f'预计剩余精力 {balance}（未核实）扣除下一场 {base.cost} 后'
                           + (f'低于预留 {base.reserve}' if base.reserve else '不足') + f'，第 {index+1} 项起未开始')
            break
        same = previous is not None and previous.item.target == item.target
        expected = balance if same else None
        session = training_run.open_session(task, native, lease, target=item.target,
                                            settings=settings, navigable=True)
        entry.status = 'stopped'
        try:
            if not same:
                # 换副本：一律回到历练列表，核对目标名称和直达按钮；上一副本入口提示按大世界识别，不再操作。
                prepare(task, native, lease, journal, lambda: session.sample(leaving=True), session.guard)
            message = training_run.run_rounds(
                current, task, native, lease, journal, session.sample, session.guard, target=item.target,
                receipt=entry.receipt, direct_only=True, turn_probe=session.turn_probe, expected_energy=expected)
        except TrainingSkip as error:
            entered = any(r.entered or r.submitted for r in entry.receipt.rounds)
            if same or entered or journal.has_pending():
                entry.note = str(error)
                report.stop = f'第 {index+1} 项{"已入场" if entered else "接续同一副本"}后停止：{error}'
                break
            try:
                page = training_return.back(task, native, lease, gateway, item.target,
                                            keep_menu=True, settings=settings)
            except Exception as failure:
                entry.note = f'{error}；返回时{failure or type(failure).__name__}'
                report.stop = f'第 {index+1} 项：{entry.note}'
                raise
            if page not in ('world', 'menu'):
                entry.note = f'{error}；未确认回到安全页面'
                report.stop = f'第 {index+1} 项未入场，且未确认回到大世界或主菜单，队列停止'
                break
            entry.status = 'skipped'
            entry.note = f'{error}；已确认回到{"大世界" if page == "world" else "主菜单"}'
            previous = None
            continue
        except Exception as error:
            entry.note = str(error) or type(error).__name__
            report.stop = f'第 {index+1} 项：{entry.note}'
            raise
        if _done(entry, journal):
            entry.status = 'done'
            previous = entry
            balance = entry.receipt.rounds[-1].energy_before - base.cost
            continue
        entry.note = str(message).splitlines()[-1] if message else '未确认本项结算'
        report.stop = f'第 {index+1} 项未打满：{entry.note}'
        break
    return report.text()
