"""国服历练。独立入口可按明确授权和精力预算连续挑战所选关卡。"""
from dataclasses import dataclass, replace
from time import monotonic

from src.daily import words_from_boxes
from src.training import _energy
from src.daily_flow.activities import check_key_runtime
from src.daily_flow.contracts import ActionPlan
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules import combat, training_targets, training_options
from src.daily_flow.modules.training_targets import EXERCISE, OFF, TARGET, TARGETS
from src.daily_flow.modules.reward_ui import Feature, unique_hit


ALLOW = '允许消耗精力领奖'
RATE = '领取倍率'
RUNS = '连续挑战上限（场）'
BUDGET = '本轮精力预算（0仅单场）'
SINGLE = '单倍（30精力）'
DOUBLE = '双倍（60精力）'
NEEDS = tuple('training_'+key for key in (
    'heading', 'prep', 'book', 'go', 'target', 'exercise', 'route', 'map', 'travel',
    'clear1', 'reward_f', 'portal1', 'portal2',
    'travel_cost', 'gate', 'gate_med', 'gate_mid', 'gate_walk', 'gate_near', 'interact',
    'start', 'fee', 'enter', 'mark', 'mark_close', 'take', 'payout',
    'confirm_text', 'confirm', 'x1', 'x2', 'selected', 'clear', 'done', 'got', 'double', 'exit',
    'reward_side', 'reward_right', 'reward_arrow',
))
TURNS = {'reward_'+direction: direction for direction in ('left', 'right', 'left_small', 'right_small')}


class TrainingSkip(RuntimeError):
    """尚未进入战斗。仅在已确认的页面允许有界返回。"""


@dataclass(frozen=True)
class Scene:
    page: str = 'unknown'
    point: tuple | None = None
    energy: int | None = None
    level: int | None = None
    alternate: tuple | None = None
    double_badge: bool = False


@dataclass
class TrainingReceipt:
    entered: bool = False
    submitted: bool = False
    verified: bool = False
    exited: bool = False
    energy_before: int | None = None


def configure(task, *, daily=False):
    training_options.configure(task, daily=daily)
    task.default_config.update({ALLOW: False, RATE: SINGLE})
    task.config_type[RATE] = {'type': 'drop_down', 'options': [SINGLE, DOUBLE]}
    if not daily:
        task.default_config.update({RUNS: 1, BUDGET: 0})
        task.config_type[RUNS] = {'min': 1, 'max': 8}
        task.config_type[BUDGET] = {'min': 0, 'max': 480}
    if hasattr(task, 'config_description'):
        task.config_description[ALLOW] = ('每次日常最多领取一次。' if daily else
                                          '单场按所选倍率收费；连打须填写本轮总预算。')
        if not daily:
            task.config_description[BUDGET] = '包含首场消费。上一场核对结算且下一场精力扣减一致才继续。'


@dataclass(frozen=True)
class RunPolicy:
    cost: int | None
    runs: int
    budget: int | None

    @classmethod
    def read(cls, task, *, daily=False):
        fee = cost(task)
        if daily:
            return cls(fee, 1, fee)
        runs, budget = task.config.get(RUNS, 1), task.config.get(BUDGET, 0)
        if type(runs) is not int or not 1 <= runs <= 8 or type(budget) is not int or not 0 <= budget <= 480:
            raise TrainingSkip('连续挑战场数或精力预算设置无效')
        if not budget:
            if runs != 1:
                raise TrainingSkip('连续挑战须填写本轮总精力预算')
            budget = fee
        return cls(fee, runs, budget)

    def allows(self, paid_rounds):
        return self.cost is not None and self.budget is not None and (paid_rounds+1)*self.cost <= self.budget


def cost(task):
    rate = task.config.get(RATE)
    return 30 if rate == SINGLE else 60 if rate == DOUBLE else None


def authorized(task):
    return task.config.get(ALLOW) is True and cost(task) is not None


def _read(task, frame, region):
    import cv2
    x,y,r,b = region
    crop = cv2.resize(frame[y:b,x:r,:3], None, fx=3, fy=3)
    boxes = task.ocr(frame=crop, threshold=.80, log=False, screenshot=False)
    # 保留原画面位置，精力用原历练模块的唯一数值与分母检查。
    from src.daily import Word
    return [Word(v.text, (x+v.x*(r-x))/1920, (y+v.y*(b-y))/1080)
            for v in words_from_boxes(boxes, crop.shape[1], crop.shape[0])]


def _balance(task, frame, x):
    value = _energy(_read(task, frame, (x,34,x+99,83)), ())
    return value[0] if value else None


def locked_detail(frame, hit):
    # 锁定原因会随危情等级和关卡条件变化，只核对详情版式与底部红色提示。
    if not (hit('training_return_enemy', 1415,306,1614,405,.86)
            and hit('training_return_preview', 1415,779,1607,860,.86)):
        return False
    b, g, r = frame[947:1025,1439:1884,:3].astype('int16').transpose(2,0,1)
    return ((r > 148) & (r-g > 78) & (r-b > 75)).sum() >= 120


def _difficulty(frame, task, hit, target, enter):
    from src.daily_flow.modules.training_level import read_levels, level_point
    levels = read_levels(frame, hit)
    if not levels:
        return Scene()
    selected, highest = levels
    if not (1 <= selected <= 6 and 1 <= highest <= 6):
        return Scene()
    if (selected > highest) != (enter is None):
        return Scene()
    def text(box):
        return ''.join(w.text for w in _read(task, frame, box)).replace(' ', '')
    if text((97,37,292,98)) != target:
        return Scene()
    expected = target+'·'+'一二三四五六'[selected-1]+'阶'
    if text((1432,88,1720,157)) != expected:
        return Scene()
    energy = _balance(task,frame,1623)
    if selected != highest:
        return Scene('difficulty',level_point(highest),energy,highest)
    return Scene('enter',enter,energy,highest)


def _reward_marker(frame, hit):
    # 仅在刚完成本场战斗且已回到可移动的大世界时跟随奖励图标。
    if not (hit('hud_h',310,25,365,88,.84)
            and (hit('hud_alt',1780,77,1895,135,.81) or hit('hud_esc',1780,77,1895,135,.81))):
        return Scene()
    side = hit('training_reward_side', 1510,305,1700,495,.82)
    if side:
        x, y = side
        box = x+18, y-24, x+48, y+15
        arrow = (hit('training_reward_right', *box, .70)
                 or hit('training_reward_arrow', *box, .70))
        bright = (frame[y-23:y+12,x+20:x+47,:3].min(axis=2) > 220).sum()
        if arrow and 18 <= bright <= 86:
            return Scene('reward_right')
        return Scene()
    # 图标进视野后跟随其横向位置。只在正前方短按 W，绝不以等待时长推算移动。
    marker = (hit('training_mark', 360,140,1560,435,.88)
              or hit('training_mark_close', 360,140,1560,435,.90))
    if not marker:
        return Scene()
    dx = marker[0]-960
    if abs(dx) <= 180:
        return Scene('reward_walk')
    turn = 'right' if dx > 0 else 'left'
    return Scene('reward_'+turn+('_small' if abs(dx) < 340 else ''))


def _same_view(before, after):
    # 只有无消费的导航按钮可容许少量位移，第三帧使用最新坐标。
    return before == after or bool(
        before and before.page in ('prep','list','travel') and before.point and after.point
        and replace(before, point=after.point) == after
        and max(abs(a-b) for a,b in zip(before.point,after.point)) <= 4)


def recognize(frame, task, hit, in_run=False, target=EXERCISE):
    if training_targets.indirect(hit):
        raise TrainingSkip('没有副本直达按钮，未前往或追踪')

    def mark(name, x, y, r, b, threshold=.90):
        return hit('training_'+name, x, y, r, b, threshold)

    unknown = Scene()
    if target not in TARGETS:
        return unknown
    if mark('done', 838,185,1090,296,.84):
        leave = mark('exit', 601,936,809,1037,.83)
        if leave and mark('got', 895,253,1033,333):
            return Scene('result', leave, double_badge=bool(mark('double', 575,410,687,492,.84)))
        return unknown
    if mark('payout', 438,246,701,351):
        confirm = mark('confirm', 1040,711,1223,813,.83)
        if not (confirm and mark('confirm_text', 513,337,1039,415)
                and mark('x1', 673,439,963,521,.85) and mark('x2', 669,567,1004,669,.85)):
            return unknown
        texts = [tuple(w.text.lower() for w in _read(task, frame, roi))
                 for roi in ((761,451,941,508),(763,585,1013,640))]
        if texts != [('x30获取奖励',),('x60获取2倍奖励',)]:
            return unknown
        energy = _balance(task, frame, 1742)
        if energy is None or frame[746:780, 1028:1070, :3].mean() < 165:
            return unknown
        def radio(key, y):
            return mark(key, 1284,y-26,1345,y+26,.91)
        one, two = radio('selected',477), radio('selected',611)
        # 亮暗空圈取决于悬停位置，不由行号决定。每行仍要求模板与圆心状态一致。
        empty1 = radio('clear1',477) or radio('clear',477)
        empty2 = radio('clear',611) or radio('clear1',611)
        # 模板之外核对圆心亮点。切换动画中两行同时亮或都暗时不给出确认目标。
        def dots(y):
            return (frame[y-5:y+6, 1309:1320, :3].min(axis=2) > 93).sum()
        if one and not two and empty2 and not empty1 and dots(477) >= 45 and dots(611) < 10:
            return Scene('single', confirm, energy, alternate=empty2)
        if two and not one and empty1 and not empty2 and dots(611) >= 45 and dots(477) < 10:
            return Scene('double', confirm, energy, alternate=empty1)
        return unknown

    if hit('combat_clock',870,140,999,214,.74):
        # 计时器仍在而目标或右侧 HUD 暂时漏检，不接管交互。
        return Scene('battle') if combat.training_visible(frame, hit) else unknown
    key = mark('interact', 896,504,986,628,.81) or mark('reward_f',896,504,986,628,.85)
    if key and mark('take', 1021,505,1223,630,.84):
        return Scene('reward_prompt')
    if in_run:
        return unknown if key else _reward_marker(frame, hit)
    if key and mark('start', 1021,505,1223,630,.86):
        return Scene('open_prompt')
    if mark('fee',1553,877,1808,964):
        enter = mark('enter',1525,950,1817,1035,.83)
        return _difficulty(frame,task,hit,target,enter) if enter else unknown
    if locked_detail(frame, hit):
        return _difficulty(frame,task,hit,target,None)
    return unknown if key else training_targets.recognize(frame, task, hit, target)


def execute(task, native, lease, journal, sample, guard, *, target=EXERCISE, receipt=None, direct_only=False, expected_energy=None):
    if target not in TARGETS:
        raise RuntimeError('未选择可执行的历练目标')
    if receipt is None:
        receipt = TrainingReceipt()
    if receipt.submitted:
        raise RuntimeError('本轮已有历练领奖提交，不再重复')
    limit = cost(task)
    allowed = authorized(task)
    reward = False
    def wait(accepted, timeout=10, *, reason='未确认历练下一步，停止操作'):
        until = monotonic()+timeout
        last = None
        while monotonic() < until:
            guard()
            view = sample(reward)
            if view.page == 'result' and 'result' in accepted:
                # 成功过场中角标可能稍晚出现。缺少角标本身不能证明单倍到账。
                if limit == 30 and view.double_badge:
                    raise RuntimeError('单倍提交后出现双倍标记，需人工核对')
                if limit == 60 and not view.double_badge:
                    view = Scene()
            if view.page in accepted and _same_view(last, view):
                return view
            last = view
            task.sleep(.08)
        if direct_only and not receipt.entered:
            raise TrainingSkip(reason)
        raise RuntimeError(reason)

    def can_pay():
        return allowed and authorized(task) and cost(task) == limit

    def check_budget():
        guard()
        if not can_pay():
            raise RuntimeError('未授权消耗精力或领取倍率变化，已停止')

    def skip(reason):
        if direct_only:
            raise TrainingSkip(reason)
        return reason

    def send(view, paid=False):
        check = check_budget if paid else guard
        check()
        journal.assert_clear()
        fresh = sample(reward)
        if not _same_view(view, fresh):
            raise RuntimeError('历练目标已变化，未发送')
        view = fresh
        if view.page == 'scroll':
            if target != '腐化实验':
                raise TrainingSkip('列表与所选目标不符')
            native.training_scroll(view.point, check)
            task.sleep(.40)
        elif view.page in ('single', 'double'):
            y = 477 if limit == 30 else 611
            if not view.alternate or not (1284 <= view.alternate[0] <= 1345 and abs(view.alternate[1]-y) <= 12):
                raise RuntimeError('未确认目标倍率的未选中圆点')
            native.click_client('training_'+view.page, view.alternate, check)
        elif view.point:
            native.click_client('training_'+view.page, view.point, check)
        elif view.page in ('open_prompt','reward_prompt'):
            native.activity_keys(('f',), .06, check)
        else:
            raise RuntimeError('没有可执行的历练动作')
        task.sleep(.06)

    def approach(view, walk, prompt):
        routes = {walk,prompt}
        if reward:
            routes.update(TURNS)
        if view.page not in routes:
            return view
        moves = turns = 0
        for _ in range(42):
            if view.page == prompt:
                return view
            check = check_budget if reward else guard
            check()
            journal.assert_clear()
            fresh = sample(reward)
            if fresh != view:
                # 接近过程中 F 提示可能恰好出现，取消原移动，先确认新状态。
                if fresh.page not in routes and fresh.page not in ('unknown','world'):
                    raise RuntimeError('接近目标时页面变化，停止移动')
                view = wait({prompt} if fresh.page == prompt else routes, 3)
                continue
            if view.page == walk and moves < 18:
                native.activity_keys(('w',), .12, check)
                if moves == 0:
                    task.info_set('历练导航', '走向奖励' if reward else '走向历练入口')
                moves += 1
            elif reward and view.page in TURNS and turns < 12:
                native.training_turn(TURNS[view.page], check)
                turns += 1
                direction = '右' if 'right' in TURNS[view.page] else '左'
                task.info_set('历练导航', f'奖励在{direction}侧，调整视角 {turns}/12')
            else:
                break
            task.sleep(.06)
            view = wait(routes, 3, reason='未确认目标指引或交互提示，停止移动')
        raise RuntimeError('接近目标未完成，未继续移动')

    journal.assert_clear()
    starts = {'prep', 'scroll', 'list', 'travel', 'gate_walk', 'open_prompt', 'difficulty', 'enter', 'battle'}
    if expected_energy is not None:
        starts.add('world')  # 明确退出到大世界可报告停止，但不能从这里重新寻路。
    view = wait(starts, 6)
    if direct_only and view.page not in ('prep', 'scroll', 'list'):
        raise TrainingSkip('一键日常需从历练列表核对直达传送，未接管现场')
    baseline = view.energy
    if expected_energy is not None and view.page not in ('gate_walk', 'open_prompt', 'difficulty', 'enter'):
        return skip('连续挑战未回到本副本入口，不重新传送或接管战斗')
    if expected_energy is not None and view.page in ('difficulty', 'enter') and baseline != expected_energy:
        return skip(f'精力读数和上场扣减不符（应剩 {expected_energy}），不继续挑战')
    if view.page == 'prep':
        if not can_pay() or baseline is None or baseline < limit:
            return skip('精力或授权不足，未切换历练分类')
        send(view, True)
        view = wait({'list','scroll'})
        if view.energy != baseline:
            return skip('切换历练分类时精力读数变化，未前往')
    if view.page == 'scroll':
        if not can_pay() or baseline is None or baseline < limit:
            return skip('精力或授权不足，未翻动列表')
        send(view, True)
        view = wait({'list'}, 4, reason='下翻一次后未确认副本按钮')
        if view.energy != baseline:
            return skip('翻页时精力读数变化，未前往')
    if view.page == 'list':
        if not can_pay() or baseline is None or baseline < limit:
            return skip('精力或授权不足，未从历练列表出发')
        send(view, True)
        if direct_only:
            view = wait({'travel'}, reason='未确认所选历练支持直接快速移动，未执行跑图或追踪')
        else:
            view = wait({'travel','open_prompt','difficulty','enter'})
    if view.page == 'travel':
        if not can_pay():
            return '未授权精力，未确认快速移动'
        send(view, True)
        view = wait({'gate_walk','open_prompt','difficulty','enter'}, 32)
    view = approach(view, 'gate_walk', 'open_prompt')
    if view.page == 'open_prompt':
        send(view)
        view = wait({'difficulty','enter'}, 5, reason='未确认最高已解锁难度或标价')
    if expected_energy is not None and view.page in ('difficulty', 'enter') and view.energy != expected_energy:
        return skip(f'精力读数和上场扣减不符（应剩 {expected_energy}），不继续挑战')
    if view.page == 'difficulty':
        if (not can_pay() or view.energy is None or view.energy < limit
                or (baseline is not None and view.energy != baseline)):
            return skip('切换难度前精力或授权不足')
        wanted, baseline = view.level, view.energy
        send(view, True)
        view = wait({'enter'}, 5, reason='最高档选择后未确认难度')
        if view.level != wanted:
            return skip('选中难度与最高已解锁档不符')
    if view.page == 'enter':
        if (not can_pay() or view.energy is None or view.energy < limit
                or (baseline is not None and baseline != view.energy)):
            return skip('入场前未确认精力与授权，未进入')
        baseline = view.energy
        task.info_set('最高已解锁难度', f'第 {view.level} 阶')
        receipt.energy_before = baseline
        receipt.entered = True
        send(view, True)
        view = wait({'battle'}, 32)
    if view.page != 'battle':
        raise RuntimeError('未确认限时战斗')
    receipt.entered = True
    task.info_set('历练', combat.run_combat(task, native, lease, journal, training=True, runtime_guard=guard))
    if not can_pay() or baseline is None:
        return '无入场前精力基线或未授权，战斗已停止，未领取或放弃奖励'
    reward = True
    view = wait({'reward_walk','reward_prompt',*TURNS}, 14, reason='未确认战后奖励指引，未移动或领奖')
    view = approach(view, 'reward_walk', 'reward_prompt')
    send(view, True)
    view = wait({'single','double'})
    if view.energy != baseline:
        return '战后精力已变化，不确认领取'
    desired, label = ('single', '单倍') if limit == 30 else ('double', '双倍')
    if view.page != desired:
        send(view, True)
        view = wait({desired})
    check_budget()
    if (view.energy != baseline or not view.point
            or not (1040 <= view.point[0] < 1223 and 711 <= view.point[1] < 813)
            or sample(reward) != view):
        raise RuntimeError(f'领奖前未确认精力、{label}选项和领取按钮')
    check_budget()
    plan = ActionPlan('training','training_reward',desired,'training_confirm',
                      f'{target}，入场前精力 {baseline}，{label}标价 {limit}，核对历练成功及获得页面',mutating=True)
    token = journal.begin(plan)
    if not token:
        raise RuntimeError('未取得领取记录')
    try:
        check_budget()
        receipt.submitted = True
        native.click_client('training_confirm', view.point, check_budget)
        result = wait({'result'}, 14)
        journal.confirm(token, f'{label}提交后连续两帧历练成功、获得和退出按钮，未核对库存或剩余精力')
        receipt.verified = True
    except Exception:
        journal.mark_uncertain(token, f'{label}领取结果未明，不重试')
        raise
    reward = False
    send(result)
    wait({'open_prompt','gate_walk','world'}, 20)
    receipt.exited = True
    if limit == 30:
        return '已按单倍提交，确认历练成功、获得和退出。未核实实际倍率、数量或剩余精力'
    return '历练成功，已显示双倍奖励并退出。未核对库存或剩余精力'


def run_training(task, native, lease, journal, prepare=None, *, target=EXERCISE, receipt=None, direct_only=False):
    if target not in TARGETS:
        raise RuntimeError('当前历练目标未适配，未执行')
    task.info_set(TARGET, target)
    gate = FrameGate()
    deadline = monotonic()+min(900, max(10, int(task.config['总超时（秒）'])))
    features = task.executor.feature_set
    original_rate = cost(task)
    original_allow = authorized(task)
    checked = False
    policy = RunPolicy.read(task, daily=direct_only)

    def guard():
        lease.assert_valid()
        check_key_runtime(task)
        task.check_exit_policy()
        if training_options.selected(task.config, daily=direct_only) != target:
            raise RuntimeError('历练目标已变化，本轮停止')
        if cost(task) != original_rate or authorized(task) != original_allow:
            raise RuntimeError('历练倍率或授权变化，本轮停止')
        if RunPolicy.read(task, daily=direct_only) != policy:
            raise RuntimeError('历练场数或预算变化，本轮停止')
        native.check()
        if monotonic() >= deadline:
            raise RuntimeError('历练任务达到总超时')

    def sample(reward=False):
        nonlocal checked
        guard()
        frame = gate.accept(task.next_frame(), task.executor)
        if (frame.shape[:2] != (1080,1920) or native.size != (1920,1080)
                or task.executor.method.hwnd_window is not native.hwnd_window
                or native.hwnd_window.hwnd != native.target):
            raise RuntimeError('历练窗口或客户区变化')
        if not checked:
            from src.daily_flow.modules.training_level import NEEDS as LEVEL_NEEDS
            if not features.check_size(frame) or not all(
                    features.feature_exists('sp_auto_'+k) for k in (*NEEDS,*combat.NEEDS,*LEVEL_NEEDS)):
                raise TrainingSkip('本地历练或战斗模板不完整')
            checked = True

        def hit(name,x,y,r,b,threshold=.90):
            return unique_hit(frame,features,Feature('sp_auto_'+name, (x/1920,y/1080,r/1920,b/1080)),threshold)

        view = recognize(frame, task, hit, reward, target)
        if prepare and not reward and view.page == 'unknown':
            from src.daily_flow.modules.training_nav import navigation_scene
            view = navigation_scene(frame, task, features, hit)
        guard()
        return view

    if original_allow and not policy.allows(0):
        raise TrainingSkip('本轮精力预算低于单场费用，未入场')
    if prepare:
        prepare(task, native, lease, journal, sample, guard)
    return run_rounds(policy, task, native, lease, journal, sample, guard,
                      target=target, receipt=receipt, direct_only=direct_only)


def run_rounds(policy, task, native, lease, journal, sample, guard, *,
               target, receipt=None, direct_only=False):
    # 一键日常继续以原单场回执为准；独立入口才允许连续挑战。
    results = []
    expected = None
    for index in range(policy.runs):
        guard()
        journal.assert_clear()
        if index and (not policy.allows(index) or expected < policy.cost):
            results.append('预算或剩余精力不足以领取下一场，已停止')
            break
        current = receipt if index == 0 and receipt is not None else TrainingReceipt()
        message = execute(task, native, lease, journal, sample, guard, target=target, receipt=current,
                          direct_only=direct_only, expected_energy=expected)
        if policy.runs == 1:
            return message
        results.append(f'第 {index+1} 场：{message}')
        if not (current.submitted and current.verified and current.exited and current.energy_before is not None):
            break
        expected = current.energy_before - policy.cost
        task.info_set('本轮核对场数', index+1)
    return '\n'.join(results)
