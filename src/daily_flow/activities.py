"""独立活动任务。付费领奖均需用户开启并设置行程上限。"""
from contextlib import ExitStack
from time import monotonic, sleep

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules.reward_ui import Feature, unique_hit

# 仅允许录像中见过的交互区。红藤桌边服务只允许下一回合。
AREAS = {
    'coffee': {'stage': [(105,90,265,155)], 'list': [(1523,881,1810,980)],
               'beans': [(1490,260,1815,524), (1590,953,1742,1023)],
               'extras': [(1490,260,1815,750), (1590,953,1742,1023)]},
    'vine': {'challenge': [(1535,871,1810,1012)], 'round': [(800,911,1143,1012)],
             'stage': [(1745,975,1810,1004),(1638,975,1698,1004)],
             'round_win': [(940,953,981,986)],
             'hand': [(576,672,621,711),(1099,672,1143,711)],
             'shop': [(1175,942,1248,996)]},
    'riding': {'setup': [(1421,905,1605,1001)], 'score': [(935,1001,990,1040)]},
}


def point_allowed(mode, page, point):
    x,y = point
    if mode == 'vine' and page == 'hand' and y in (780, 965):
        return x in range(581, 1352, 110)
    return any(l <= x < r and t <= y < b for l,t,r,b in AREAS[mode].get(page, ()))


def continuation(result, advance, repeats, marked_last):
    if result.get('page') != 'result' or result.get('won') is not True:
        return None
    if result.get('next'):
        if advance and not marked_last and result.get('last') is not True:
            return '下一关', result['next']
        return None
    if (repeats > 0 and result.get('again') and
            (result.get('last') is True or (marked_last and result.get('last') is None))):
        return '重新挑战', result['again']
    return None


def hold_keys(controller, keys, seconds, guard, release_when=None):
    # 释放不要求窗口仍在前台。某一键释放异常也要继续释放其余键。
    with ExitStack() as held:
        for key in keys:
            guard()
            control, code = controller(key)
            held.callback(control.release, code)
            control.press(code)
        end = monotonic() + seconds
        while monotonic() < end:
            guard()
            if release_when and release_when():
                break
            sleep(min(.005 if release_when else .025, max(0, end-monotonic())))


def check_key_runtime(task):
    # OK 的 check_enabled() 默认会等暂停结束，持键期间必须使用非阻塞检查。
    executor = task.executor
    event = getattr(executor, 'exit_event', None)
    if event is not None and event.is_set():
        raise RuntimeError('助手正在退出，已停止活动按键')
    if getattr(task, 'paused', False) or getattr(executor, 'paused', False):
        raise RuntimeError('活动已暂停，停止按键')
    executor.check_enabled(check_pause=False)


def result_route(state, mode, hit, advance, repeats, marked_last):
    if state.get('won') is not True or (not advance and repeats <= 0):
        return None
    # 限制在结算底栏。禁止把其他位置的同名入口或未经模板复核的坐标当作切关控件。
    next_button = hit(mode+'_next_stage', 460, 912, 1460, 1040, .95)
    if state.get('next') and state['next'] != next_button:
        return None
    last = state.get('last')
    if hit(mode+'_last_stage', 0, 0, 1920, 1080, .95):
        if last is False:
            return None
        last = True
    return continuation(dict(state, next=next_button, last=last), advance, repeats, marked_last)


def run_activity(task, native, lease, journal, mode, player_cls, templates):
    with ExitStack() as controls:
        return _play(task, native, lease, journal, mode, player_cls, templates, controls)


def _play(task, native, lease, journal, mode, player_cls, templates, controls):
    from src.daily_flow.modules import activity_nav
    deadline = monotonic() + int(task.config['总超时（秒）'])
    repeats = int(task.config['末关额外次数'])
    marked_last = task.config['当前关为末关'] is True
    advance = task.config['通关后进入下一关'] is True
    budget = task.config.get('本轮空闲行程上限', 0)
    rounds = task.config.get('本轮最多局数', 1) if mode == 'coffee' else None
    reward_checked = False
    entered_coffee = False
    race = None
    accelerating = False
    raced = False
    result_before = None
    spent = completed = 0
    features = task.executor.feature_set
    gate = FrameGate()
    player = player_cls()
    previous = last_click = None
    starting = True
    pending_hand = None
    played = False
    checked = False
    changed = last_seen = monotonic()

    def guard(holding=False):
        lease.assert_valid()
        if holding or race is not None:
            check_key_runtime(task)
        else:
            check_task_runtime(task)
        if monotonic() >= deadline:
            raise RuntimeError('达到活动总超时')
        native.check()

    def read_frame():
        guard()
        frame = gate.accept(task.next_frame(), task.executor)
        if (frame.shape[:2] != (1080,1920) or native.size != (1920,1080)
                or task.executor.method.hwnd_window is not native.hwnd_window
                or native.hwnd_window.hwnd != native.target):
            raise RuntimeError('活动窗口或客户区发生变化')
        return frame

    def matcher(frame):
        def hit(name, x, y, r, b, threshold=.90):
            return unique_hit(frame, features, Feature('sp_auto_'+name,
                              (x/1920, y/1080, r/1920, b/1080)), threshold)
        return hit

    if mode == 'riding':
        from src.daily_flow.modules.riding_input import RaceKeys
        race = controls.enter_context(RaceKeys(native, lambda: guard(holding=True)))
        if task.config.get('自动领取骑术奖励') is True:
            if task.config.get('仅测试首圈') is not False:
                return '自动领奖需要关闭「仅测试首圈」'
            if type(budget) is not int or budget != 25:
                return '自动领取骑术奖励需将本轮空闲行程上限设为 25'
    if mode == 'vine' and task.config.get('自动领取红藤奖励') is True:
        if type(budget) is not int or budget != 5:
            return '自动领取红藤奖励需将本轮空闲行程上限设为 5'
    while True:
        frame = read_frame()
        if not checked:
            if not features.check_size(frame) or any(not features.feature_exists(k) for k in templates):
                raise RuntimeError('缺少活动模板')
            checked = True

        hit = matcher(frame)
        state = player.step(frame, task, hit)
        page = state['page']
        if race is not None and (page != 'race' or not state.get('keys')):
            race.release()
            accelerating = False
        if starting and page == 'unknown':
            first = activity_nav.observe(mode, frame, task, hit)
            if first:
                status = activity_nav.navigate(mode, first, task, native, journal, guard, read_frame, matcher)
                if status:
                    return status
                starting = False
                changed = last_seen = monotonic()
                continue
        elif page not in ('unknown', 'transition'):
            starting = False
        if page != 'result':
            result_before = None
        guard()
        now = monotonic()
        if page in ('unknown', 'transition'):
            previous = None
            if now - last_seen > 18:
                return '未确认活动画面，停止操作' if not last_click else f'「{last_click[1]}」后未确认活动画面，已停止'
            task.sleep(.08)
            continue
        if page in ('stuck', 'lap_unknown', 'lap_done'):
            return state['label']
        last_seen = now
        point = state.get('click')
        label = state.get('label', page)
        if mode == 'vine' and page == 'hand' and pending_hand:
            # 结算动画中已选牌会先落下。只有对应次数扣减才是本手提交回执。
            counter, before = pending_hand
            if state.get(counter) != before - 1:
                previous = None
                if now-changed > 7:
                    return '未确认出牌或弃牌次数减少，停止操作'
                task.sleep(.08)
                continue
        if page == 'result':
            if not played:
                if last_click is None or now-changed > 10:
                    return '当前停在结算页，不重复提交'
                task.sleep(.15)
                continue
            claim_ride = (mode == 'riding' and raced and state.get('skip')
                          and task.config.get('自动领取骑术奖励') is True and budget == 25)
            claim_vine = (mode == 'vine' and task.config.get('自动领取红藤奖励') is True
                          and budget == 5)
            if claim_ride or claim_vine:
                if result_before != state:
                    result_before = state
                    task.sleep(.12 if claim_ride else .45)
                    continue
                if claim_ride:
                    from src.daily_flow.modules import riding_reward as reward
                    name = '骑术'
                else:
                    from src.daily_flow.modules import vine_reward as reward
                    name = '红藤'

                def reward_frame(**kwargs):
                    sample = read_frame()
                    return reward.read_reward(sample, task, matcher(sample), **kwargs)

                cost = reward.claim_once(task, native, lease, journal, reward_frame, guard, budget)
                if not cost:
                    return f'{name}费用或奖励未确认，未领取'
                budget -= cost
                spent += cost
                task.info_set('本轮已核验行程消耗', spent)
                return f'{name}结算，已核验 {cost} 点行程扣减和 {reward.AMOUNT} 道具回执'
            if mode == 'coffee' and not reward_checked:
                if type(rounds) is not int or not 1 <= rounds <= 31:
                    return '咖啡局数设置无效'
                if task.config.get('自动领取咖啡奖励') is True and type(budget) is int and 20 <= budget <= 300:
                    if state != result_before:
                        result_before = state
                        task.sleep(.18)
                        continue
                    from src.daily_flow.modules.coffee_reward import claim_once, read_reward

                    def reward_frame():
                        sample = read_frame()
                        return read_reward(sample, task, matcher(sample))

                    cost = claim_once(task, native, lease, journal, reward_frame, guard, budget)
                    if not cost:
                        return '结算未确认或行程不足，未提交领取'
                    budget -= cost
                    spent += cost
                    task.info_set('本轮已核验行程消耗', spent)
                completed += 1
                reward_checked = True
                task.info_set('营业已结算', completed)
                if completed >= rounds:
                    return f'营业结算 {completed} 局，核验消耗 {spent} 点空闲行程'
                if spent:
                    # 领取后按钮位置变化，重新取帧。绝不复用领奖前的重试坐标。
                    previous = None
                    continue
            # 下一关和末关须来自当前玩法的专用本地模板，不从页码或列表位置推断。
            route = result_route(state, mode, hit, advance, repeats, marked_last)
            if not route:
                return f'到达结算页，已停止。本轮核验消耗 {spent} 点空闲行程'
            label, point = route
        if page in ('race','hand','beans','extras','brew','foam','round','round_win','shop','finish','score'):
            played = True
        signature = (page, label, point, state.get('cards'), state.get('selected'),
                     state.get('plays'), state.get('discards'))
        if point:
            # 按钮在悬停时可能偏移几像素。同一操作须等内容更新，不能靠坐标变化重发。
            identity = signature[:2] + signature[3:]
            if signature != previous or identity == last_click:
                if identity == last_click and now-changed > 7:
                    return '点击后界面未变化，已停止'
                previous = signature
                task.sleep(.25 if mode == 'vine' and page == 'stage' else .06)
                continue
            if page != 'result' and not point_allowed(mode, page, point):
                return '操作目标超出已确认区域'
            # 结算仅接受已定位的无消耗控件。复查当前文字，以免动画将按钮换成领奖。
            if page == 'result':
                x,y = point
                if not (110 < x < 1810 and 80 < y < 1030):
                    return '结算位置不明确'
                if label == '重新挑战' and not (955 <= y <= 1020 and (900 <= x <= 1020 or 1150 <= x <= 1260)):
                    return '重试按钮超出已验证区域'
                labels = task.ocr(frame=frame[y-34:y+34,x-110:x+110,:3], threshold=.86,
                                  log=False, screenshot=False)
                if [b.name.strip() for b in labels] != [label]:
                    return '结算按钮未确认'
                if label == '下一关':
                    if not (500 <= x <= 1420 and 946 <= y <= 1020):
                        return '下一关按钮超出结算底栏'
                    nearby = task.ocr(frame=frame[max(0,y-108):y+44, max(0,x-183):x+183,:3],
                                      threshold=.65, log=False, screenshot=False)
                    if [b.name.strip() for b in nearby] != [label]:
                        return '下一关附近有其他提示，未点击'
            journal.assert_clear()
            guard()
            native.click_client('activity_'+page, point, guard)
            if mode == 'vine':
                if page == 'hand' and point[1] == 692:
                    counter = 'plays' if state['action'] == 'play' else 'discards'
                    pending_hand = (counter, state[counter])
                elif page in ('round', 'round_win', 'shop', 'result'):
                    pending_hand = None
            task.info_set('当前操作', label)
            last_click, changed = identity, now
            previous = None
            if page == 'result':
                if label == '重新挑战':
                    repeats -= 1
                else:
                    marked_last = False
                player = player_cls()
                played = False
                reward_checked = False
                result_before = None
                task.info_set('剩余重复次数', repeats)
            task.sleep(.30 if mode=='vine' else .14)
        elif 'keys' in state:
            if (mode, page) == ('coffee', 'enter'):
                if entered_coffee or state['keys'] != ('f',) or state['seconds'] != .06:
                    return '咖啡机入口未变化，已停止'
                entered_coffee = True
            elif (mode, page) in {('coffee', 'brew'), ('coffee', 'foam')}:
                if state['keys'] != ('space',):
                    return '咖啡按键与制作阶段不匹配'
            elif race is not None and page == 'race':
                journal.assert_clear()
                race.update(state['keys'], state['seconds'])
                raced = True
                boost = 'shift' in state['keys']
                if boost != accelerating:
                    task.info_set('骑术加速指令', '按住 Shift' if boost else '松开 Shift')
                    accelerating = boost
                last_click = previous = None
                changed = now
                sleep(.015)
                continue
            else:
                return '按键与活动不匹配'
            journal.assert_clear()
            if page == 'brew' and state.get('target_y'):
                from src.daily_flow.modules.coffee import heat_release
                def release():
                    live = native.capture.get_frame_for_probe(.04)
                    return heat_release(live, state['target_y']) is not False
                native.activity_keys(('space',), 1.1, lambda: guard(holding=True), release_when=release)
            else:
                native.activity_keys(state['keys'], state['seconds'], lambda: guard(holding=True))
            last_click = previous = None
            changed = now
        else:
            previous = None
            if now-changed > 25:
                return '等待活动状态变化超时'
            task.sleep(.035 if page in ('brew','foam') else .10)
