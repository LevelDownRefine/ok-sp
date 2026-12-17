"""国服历练。每次仅处理所选关卡一场和一次双倍结算。"""
from dataclasses import dataclass
from time import monotonic

from src.daily import words_from_boxes
from src.training import _energy
from src.daily_flow.activities import check_key_runtime
from src.daily_flow.contracts import ActionPlan
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules import combat, training_targets
from src.daily_flow.modules.training_targets import EXERCISE, OFF, TARGET, TARGETS
from src.daily_flow.modules.reward_ui import Feature, unique_hit


ALLOW = '允许双倍领奖（消耗60精力）'
BUDGET = '本轮精力上限'
COST = 60
NEEDS = tuple('training_'+key for key in (
    'heading', 'prep', 'book', 'go', 'target', 'exercise', 'route', 'map', 'travel',
    'clear1', 'reward_f', 'portal1', 'portal2',
    'travel_cost', 'gate', 'gate_med', 'gate_mid', 'gate_walk', 'gate_near', 'interact',
    'start', 'fee', 'enter', 'mark', 'mark_close', 'take', 'payout',
    'confirm_text', 'confirm', 'x1', 'x2', 'selected', 'clear', 'done', 'got', 'double', 'exit',
))


class TrainingSkip(RuntimeError):
    """尚未进入战斗。仅在已确认的页面允许有界返回。"""


@dataclass(frozen=True)
class Scene:
    page: str = 'unknown'
    point: tuple | None = None
    energy: int | None = None
    level: int | None = None


@dataclass
class TrainingReceipt:
    entered: bool = False
    submitted: bool = False
    verified: bool = False
    exited: bool = False


def configure(task, *, daily=False):
    options = [OFF, *TARGETS] if daily else list(TARGETS)
    task.default_config.update({TARGET: options[0], ALLOW: False, BUDGET: 0})
    task.config_type[TARGET] = {'type': 'drop_down', 'options': options}
    task.config_type[BUDGET] = {'min': 0, 'max': COST, 'step': COST}
    if hasattr(task, 'config_description'):
        task.config_description[TARGET] = '只去直达副本，自动选择最高已解锁难度。日常无法确认难度时跳过此项。'
        task.config_description[BUDGET] = '上限 60 精力，只确认一次双倍领奖。0 表示不授权消耗。'


def authorized(task):
    budget = task.config.get(BUDGET, 0)
    return task.config.get(ALLOW) is True and type(budget) is int and budget == COST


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


def _difficulty(frame, task, hit, target, enter):
    from src.daily_flow.modules.training_level import read_levels, level_point
    levels = read_levels(frame, hit)
    if not levels:
        return Scene()
    selected, highest = levels
    if not 1 <= selected <= highest <= 6:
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
        if (leave and mark('got', 895,253,1033,333) and mark('double', 575,410,687,492,.84)):
            return Scene('result', leave)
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
        if energy is None:
            return unknown
        def radio(key, y):
            return mark(key, 1284,y-26,1345,y+26,.91)
        one, two = radio('selected',477), radio('selected',611)
        empty1, empty2 = radio('clear1',477), radio('clear',611)
        if one and not two and empty2 and not empty1:
            return Scene('single', empty2, energy)
        if two and not one and empty1 and not empty2:
            return Scene('double', confirm, energy)
        return unknown

    key = mark('interact', 896,504,986,628,.81) or mark('reward_f',896,504,986,628,.85)
    if key and mark('take', 1021,505,1223,630,.84):
        return Scene('reward_prompt')
    if (hit('combat_clock',870,140,999,214,.74) and hit('combat_objective',54,235,275,308,.67)
            and hit('combat_e_key',1740,870,1855,928,.71)):
        return Scene('battle')
    if in_run:
        if not key and (mark('mark', 670,140,1214,352,.88) or mark('mark_close', 670,140,1214,352,.90)):
            return Scene('reward_walk')
        return unknown
    if key and mark('start', 1021,505,1223,630,.86):
        return Scene('open_prompt')
    if mark('fee',1553,877,1808,964):
        enter = mark('enter',1525,950,1817,1035,.83)
        return _difficulty(frame,task,hit,target,enter) if enter else unknown
    if target != EXERCISE:
        return training_targets.recognize(frame, task, hit, target)
    if mark('heading', 560,182,784,290):
        if mark('prep', 255,383,447,490) and mark('book',735,273,940,378):
            point = mark('go',797,412,929,490,.83)
        elif mark('target',510,276,805,382) and mark('exercise',548,590,780,694):
            point = mark('route',1455,587,1610,722,.83)
        else:
            point = mark('prep_entry', 260,378,460,487)
            return Scene('prep',point,_balance(task,frame,1571)) if point else unknown
        return Scene('list', point, _balance(task,frame,1571)) if point else unknown
    if mark('map',1362,14,1646,114) and mark('travel_cost',1482,851,1779,962,.86):
        point = training_targets.direct(frame, hit)
        return Scene('travel', point) if point else unknown
    if not key and any(mark(k,641,221,1055,473,.76)
                       for k in ('gate','gate_med','gate_mid','gate_walk','gate_near','portal1','portal2')):
        return Scene('gate_walk')
    return unknown


def execute(task, native, lease, journal, sample, guard, *, target=EXERCISE, receipt=None, direct_only=False):
    if target not in TARGETS:
        raise RuntimeError('未选择可执行的历练目标')
    if receipt is None:
        receipt = TrainingReceipt()
    if receipt.submitted:
        raise RuntimeError('本轮已有历练领奖提交，不再重复')
    reward = False
    def wait(accepted, timeout=10, *, reason='未确认历练下一步，停止操作'):
        until = monotonic()+timeout
        last = None
        while monotonic() < until:
            guard()
            view = sample(reward)
            if view.page in accepted and last == view:
                return view
            last = view
            task.sleep(.08)
        if direct_only and not receipt.entered:
            raise TrainingSkip(reason)
        raise RuntimeError(reason)

    def check_budget():
        guard()
        if not authorized(task):
            raise RuntimeError('未授权 60 精力，已停止')

    def skip(reason):
        if direct_only:
            raise TrainingSkip(reason)
        return reason

    def send(view, paid=False):
        check = check_budget if paid else guard
        check()
        journal.assert_clear()
        if sample(reward) != view:
            raise RuntimeError('历练目标已变化，未发送')
        if view.point:
            native.click_client('training_'+view.page, view.point, check)
        elif view.page in ('open_prompt','reward_prompt'):
            native.activity_keys(('f',), .06, check)
        elif view.page in ('gate_walk','reward_walk'):
            native.activity_keys(('w',), .12, check)
        else:
            raise RuntimeError('没有可执行的历练动作')
        task.sleep(.06)

    def approach(view, walk, prompt):
        for _ in range(18):
            if view.page != walk:
                return view
            send(view)
            view = wait({walk,prompt}, 2)
        raise RuntimeError('接近目标未完成，未继续移动')

    journal.assert_clear()
    view = wait({'prep','list','travel','gate_walk','open_prompt','difficulty','enter','battle'}, 6)
    if direct_only and view.page not in ('prep', 'list'):
        raise TrainingSkip('一键日常需从历练列表核对直达传送，未接管现场')
    baseline = view.energy
    if view.page == 'prep':
        if baseline is None or baseline < COST or not authorized(task):
            return skip('精力或授权不足，未切换历练分类')
        send(view, True)
        view = wait({'list'})
        if view.energy != baseline:
            return skip('切换历练分类时精力读数变化，未前往')
    if view.page == 'list':
        if baseline is None or baseline < COST or not authorized(task):
            return skip('精力或授权不足，未从历练列表出发')
        send(view, True)
        if direct_only:
            view = wait({'travel'}, reason='未确认所选历练支持直接快速移动，未执行跑图或追踪')
        else:
            view = wait({'travel','open_prompt','difficulty','enter'})
    if view.page == 'travel':
        if not authorized(task):
            return '未授权精力，未确认快速移动'
        send(view, True)
        view = wait({'gate_walk','open_prompt','difficulty','enter'}, 32)
    view = approach(view, 'gate_walk', 'open_prompt')
    if view.page == 'open_prompt':
        send(view)
        view = wait({'difficulty','enter'}, 5, reason='未确认最高已解锁难度或标价')
    if view.page == 'difficulty':
        if (view.energy is None or view.energy < COST or not authorized(task)
                or (baseline is not None and view.energy != baseline)):
            return skip('切换难度前精力或授权不足')
        wanted, baseline = view.level, view.energy
        send(view, True)
        view = wait({'enter'}, 5, reason='最高档选择后未确认难度')
        if view.level != wanted:
            return skip('选中难度与最高已解锁档不符')
    if view.page == 'enter':
        if (not authorized(task) or view.energy is None or view.energy < COST
                or (baseline is not None and baseline != view.energy)):
            return skip('入场前未确认精力与授权，未进入')
        baseline = view.energy
        task.info_set('最高已解锁难度', f'第 {view.level} 阶')
        receipt.entered = True
        send(view, True)
        view = wait({'battle'}, 32)
    if view.page != 'battle':
        raise RuntimeError('未确认限时战斗')
    receipt.entered = True
    task.info_set('历练', combat.run_combat(task, native, lease, journal))
    if not authorized(task) or baseline is None:
        return '无入场前精力基线或未授权，战斗已停止，未领取或放弃奖励'
    reward = True
    view = wait({'reward_walk','reward_prompt'}, 14)
    view = approach(view, 'reward_walk', 'reward_prompt')
    send(view, True)
    view = wait({'single','double'})
    if view.energy != baseline:
        return '战后精力已变化，不确认领取'
    if view.page == 'single':
        send(view, True)
        view = wait({'double'})
    check_budget()
    if view.energy != baseline or sample(reward) != view:
        raise RuntimeError('领奖前未确认精力和双倍选项')
    plan = ActionPlan('training','training_reward','double','training_confirm',
                      f'{target}，入场前精力 {baseline}，双倍标价 {COST}，核对历练成功及双倍奖励',mutating=True)
    token = journal.begin(plan)
    if not token:
        raise RuntimeError('未取得领取记录')
    try:
        check_budget()
        receipt.submitted = True
        native.click_client('training_confirm', view.point, check_budget)
        result = wait({'result'}, 14)
        journal.confirm(token, '连续两帧历练成功、双倍奖励和退出按钮，未核对库存或剩余精力')
        receipt.verified = True
    except Exception:
        journal.mark_uncertain(token, '双倍领取结果未明，不重试')
        raise
    reward = False
    send(result)
    wait({'open_prompt','gate_walk','world'}, 20)
    receipt.exited = True
    return '历练成功，已显示双倍奖励并退出。未核对库存或剩余精力'


def run_training(task, native, lease, journal, prepare=None, *, target=EXERCISE, receipt=None, direct_only=False):
    if target not in TARGETS:
        raise RuntimeError('当前历练目标未适配，未执行')
    task.info_set(TARGET, target)
    gate = FrameGate()
    deadline = monotonic()+min(900, max(10, int(task.config['总超时（秒）'])))
    features = task.executor.feature_set
    checked = False

    def guard():
        lease.assert_valid()
        check_key_runtime(task)
        task.check_exit_policy()
        if task.config.get(TARGET, EXERCISE) != target:
            raise RuntimeError('历练目标已变化，本轮停止')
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

    if prepare:
        prepare(task, native, lease, journal, sample, guard)
    return execute(task, native, lease, journal, sample, guard, target=target, receipt=receipt,
                   direct_only=direct_only)
