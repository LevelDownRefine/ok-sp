"""独立活动任务。付费领奖均需用户开启并设置行程上限。"""
from contextlib import ExitStack
from time import monotonic, sleep

from src.daily_flow.actions import check_task_runtime
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules.reward_ui import Feature, unique_hit

# 仅允许录像中见过的交互区。红藤桌边服务只允许下一回合。
AREAS = {
    'coffee': {'stage': [(105,90,265,155)], 'daily_stage': [(55,848,415,907)],
               'list': [(1523,881,1810,980)],
               'beans': [(1490,260,1815,524), (1590,953,1742,1023)],
               'extras': [(1490,260,1815,750), (1590,953,1742,1023)]},
    'vine': {'challenge': [(1535,871,1810,1012)], 'round': [(800,911,1143,1012)],
             'stage': [(1745,975,1810,1004),(1638,975,1698,1004)],
             'round_win': [(940,953,981,986)],
             'loss_summary': [(936,986,985,1022)],
             'hand': [(576,672,621,711),(1099,672,1143,711)],
             'shop': [(1175,942,1248,996)]},
    'riding': {'setup': [(1421,905,1605,1001)], 'score': [(935,1001,990,1040)]},
}


def point_allowed(mode, page, point):
    x,y = point
    if mode == 'vine' and page == 'hand' and y in (780, 938, 965):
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
    count = task.config.get('领取次数', 0)
    advanced = getattr(task, 'vine_retry', {})
    reread_limit = advanced.get('红藤重新识别次数', 3)
    if type(reread_limit) is not int or not 1 <= reread_limit <= 5:
        reread_limit = 3
    rereads = 0
    read_pass = 0
    retry_limit = advanced.get('红藤重试次数', 3)
    retry_delay = advanced.get('红藤重试间隔（秒）', 2)
    if type(retry_limit) is not int or not 1 <= retry_limit <= 5:
        retry_limit = 3
    if type(retry_delay) is not int or not 1 <= retry_delay <= 5:
        retry_delay = 2
    retried = 0
    if type(count) is not int or not 0 <= count <= 10:
        return '领取次数须为 0 到 10 的整数'
    if count:
        from src.daily_flow.modules import coffee_reward, vine_reward, riding_reward
        reward = {'coffee': coffee_reward, 'vine': vine_reward, 'riding': riding_reward}[mode]
        task.info_set('本轮行程上限', count * reward.COST)
    peak_takeover = False
    if mode == 'coffee':
        from src.daily_flow.modules.coffee import PEAK_OPTION
        peak_takeover = task.config.get(PEAK_OPTION) is True
        if peak_takeover and count:
            return '峰值接手不自动领奖，请将领取次数设为 0'
    reward_checked = False
    entered_coffee = False
    race = None
    accelerating = False
    raced = False
    riding_lap = None
    result_before = None
    spent = completed = 0
    features = task.executor.feature_set
    gate = FrameGate()
    player = player_cls()
    previous = last_click = None
    starting = not peak_takeover
    peak_prompted = False
    pending_hand = None
    shop_checked = False
    played = False
    checked = False
    changed = last_seen = monotonic()

    def guard(holding=False):
        lease.assert_valid()
        if type(task.config.get('领取次数', 0)) is not int or task.config.get('领取次数', 0) != count:
            raise RuntimeError('领取次数已变更，停止本轮')
        if mode == 'coffee' and (task.config.get(PEAK_OPTION) is True) != peak_takeover:
            raise RuntimeError('咖啡接手模式已变更，停止本轮')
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
        if count and task.config.get('仅测试首圈') is not False:
            return '自动领奖需要关闭「仅测试首圈」'
    while True:
        frame = read_frame()
        if not checked:
            if not features.check_size(frame) or any(not features.feature_exists(k) for k in templates):
                raise RuntimeError('缺少活动模板')
            checked = True

        hit = matcher(frame)
        if mode == 'vine':
            player.read_pass = read_pass
        state = player.step(frame, task, hit)
        page = state['page']
        if race is not None and (page != 'race' or not state.get('keys')):
            race.release()
            accelerating = False
        if starting and page == 'unknown' and not state.get('reason'):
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
            partial_hand = mode == 'vine' and bool(state.get('reason'))
            if mode == 'vine' and pending_hand:
                # 允许补牌、次数短时消失。用正常阈值继续取新帧，不能沿用上一手状态点击。
                if now-changed > 7:
                    return '未确认出牌或弃牌次数减少，也未确认回合过渡，停止操作'
                starting = False
                task.sleep(.12)
                continue
            if partial_hand:
                # 桌面标志仍在，但一张牌或次数不清。重新读整帧，不沿用残缺状态。
                starting = False
                if rereads < reread_limit:
                    rereads += 1
                    read_pass = rereads
                    task.info_set('重新识别', f"{rereads}/{reread_limit} · {state['reason']}")
                    task.sleep(.65)
                    continue
            if partial_hand or now - last_seen > 18:
                if mode == 'vine':
                    save = getattr(task, 'screenshot', None)
                    if callable(save):
                        guard()
                        cropped = frame.copy()
                        cropped[1024:, :440] = 0
                        save(name='红藤未识别', frame=cropped)
                    if rereads:
                        return f"已重新识别 {rereads} 次，{state.get('reason','未确认红藤画面')}，停止操作"
                if mode == 'coffee' and state.get('reason'):
                    return state['reason'] + '，已停止'
                return '未确认活动画面，停止操作' if not last_click else f'「{last_click[1]}」后未确认活动画面，已停止'
            task.sleep(.08)
            continue
        if page in ('stuck', 'lap_unknown', 'lap_done'):
            return state['label']
        if rereads and (page != 'hand' or previous is not None):
            task.info_set('重新识别', f'已恢复 · 复核 {rereads} 次')
            rereads = 0
        if page != 'hand':
            read_pass = 0
        last_seen = now
        point = state.get('click')
        label = state.get('label', page)
        if mode == 'vine' and page == 'hand':
            shop_checked = False
        if mode == 'vine' and page == 'hand' and pending_hand:
            # 结算动画中已选牌会先落下。只有对应次数扣减才是本手提交回执。
            counter, before = pending_hand
            if state.get(counter) != before - 1:
                previous = None
                if now-changed > 7:
                    return '未确认出牌或弃牌次数减少，停止操作'
                task.sleep(.08)
                continue
        if mode == 'coffee' and page == 'peak_setup':
            if not peak_prompted:
                task.info_set('当前操作', label)
                peak_prompted = True
            if now - changed > 30:
                return '未见手动开始峰值营业，已停止'
            task.sleep(.12)
            continue
        if page == 'result':
            if peak_takeover:
                return '峰值营业已到结算，未点击领奖、退出或重新挑战'
            if not played:
                if last_click is None or last_click[0] == 'loss_summary' or now-changed > 10:
                    return '当前停在结算页，不重复提交'
                task.sleep(.15)
                continue
            if count and not reward_checked:
                if mode == 'riding' and not (raced and state.get('skip')):
                    return '未确认本轮骑术完赛可领奖，已停止'
                if result_before != state:
                    result_before = state
                    task.sleep(.45 if mode == 'vine' else .18)
                    continue

                def reward_frame(**kwargs):
                    sample = read_frame()
                    return reward.read_reward(sample, task, matcher(sample), **kwargs)

                budget = (count-completed) * reward.COST
                cost = reward.claim_once(task, native, lease, journal, reward_frame, guard, budget)
                if cost != reward.COST:
                    return f'奖励或行程未确认，已核验领取 {completed}/{count}，消耗 {spent} 点空闲行程'
                completed += 1
                spent += cost
                reward_checked = True
                task.info_set('已核验领取', f'{completed}/{count}')
                task.info_set('本轮已核验行程消耗', spent)
                if completed == count:
                    return f'已核验领取 {completed}/{count}，消耗 {spent} 点空闲行程，末笔道具 {reward.AMOUNT}'
                # 领取按钮原位可能已变成重新挑战。只使用到账后新识别的页面。
                previous = None
                changed = monotonic()
                continue
            if count:
                point = state.get('again')
                if not point or not (1150 <= point[0] <= 1260 and 955 <= point[1] <= 1020):
                    if now-changed > 5:
                        return f'已核验领取 {completed}/{count}，未确认重新挑战，停止'
                    task.sleep(.12)
                    continue
                label = '重新挑战'
            else:
                route = result_route(state, mode, hit, advance, repeats, marked_last)
                if not route:
                    return '到达结算页，未领取。本轮核验消耗 0 点空闲行程'
                label, point = route
        if page in ('race','hand','beans','extras','brew','foam','round','round_win','shop','finish','score'):
            played = True
        signature = (page, label, point, state.get('cards'), state.get('selected'),
                     state.get('plays'), state.get('discards'))
        if point:
            # 按钮在悬停时可能偏移几像素。同一操作须等内容更新，不能靠坐标变化重发。
            identity = signature[:2] + signature[3:]
            same = identity == last_click
            # 仅在原页原目标仍清晰可见时重试。牌序、已选、弃牌和出牌次数均在签名中。
            card = (mode == 'vine' and page == 'hand' and point[1] in (780, 965)
                    and len(state.get('cards', ())) == 8 and state.get('selected') is not None)
            safe_retry = card or (mode == 'vine' and page in ('challenge', 'loss_summary', 'round_win'))
            retry = (safe_retry and same and signature == previous
                     and retried < retry_limit and now-changed >= retry_delay)
            if signature != previous or (same and not retry):
                if same and now-changed > 7:
                    return f'「{label}」后界面未变化，已停止'
                previous = signature
                if mode == 'vine' and page == 'challenge' and not same:
                    # 开场时文字先到位，右侧卡片仍在入场。等动画后再取一帧复核。
                    task.sleep(1.45)
                elif page == 'loss_summary' and not same:
                    task.sleep(1.1)
                elif card and pending_hand and not same:
                    # 弃牌次数先更新，补牌动画结束后手牌才能被选中。
                    task.sleep(.75)
                else:
                    task.sleep(.35 if mode == 'vine' and page == 'stage' else .06)
                continue
            if retry and card and point[1] == 965:
                # 避开卡片底边，仍限定在同一张未选牌的可见区域。
                point = (point[0], 938)
            if page != 'result' and not point_allowed(mode, page, point):
                return '操作目标超出已确认区域'
            if (mode == 'vine' and page == 'shop' and not shop_checked
                    and task.config.get('使用秘密线索升级牌型') is True):
                from src.daily_flow.modules.vine_shop import handle_shop

                def shop_frame():
                    sample = read_frame()
                    return sample, matcher(sample)

                shop_checked = True
                updated = handle_shop(task, native, lease, journal, shop_frame, guard)
                if updated:
                    player.levels.update(updated)
                    task.info_set('本局升级', str(updated))
                previous = None
                changed = monotonic()
                continue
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
            if page == 'loss_summary':
                def still_stats():
                    guard()
                    if getattr(native, 'point', None) != point:
                        return
                    # 光标已定位。若此时切到道具页，不能按到下方的重试按钮。
                    live = matcher(read_frame())
                    if not (live('vine_failed', 806,140,1114,251,.85)
                            and live('vine_summary_score',610,467,860,586,.84)
                            and live('vine_summary_type',1082,469,1306,572,.84)):
                        raise RuntimeError('统计页已切换，停止本次点击')
                native.click_client('activity_'+page, point, still_stats)
            elif mode == 'vine' and page == 'round_win':
                from src.daily_flow.modules.vine import round_win_prompt

                class PromptChanged(RuntimeError):
                    pass

                def still_round_win():
                    guard()
                    if (getattr(native, 'point', None) == point
                            and not round_win_prompt(matcher(read_frame()))):
                        raise PromptChanged

                try:
                    native.click_client('activity_round_win', point, still_round_win)
                except PromptChanged:
                    previous = None
                    task.sleep(.12)
                    continue
            else:
                native.click_client('activity_'+page, point, guard)
            if mode == 'coffee' and hasattr(player, 'did_click'):
                player.did_click(state)
            read_pass = 0
            retried = retried+1 if retry else 0
            if retry:
                task.info_set('本次重试', f'{label} · {retried}/{retry_limit}')
            if mode == 'vine':
                if page == 'hand' and point[1] == 692:
                    counter = 'plays' if state['action'] == 'play' else 'discards'
                    pending_hand = (counter, state[counter])
                elif card or page in ('round', 'round_win', 'loss_summary', 'shop', 'result'):
                    pending_hand = None
            task.info_set('当前操作', label)
            last_click, changed = identity, monotonic()
            previous = None
            if page == 'result':
                if not count:
                    if label == '重新挑战':
                        repeats -= 1
                    else:
                        marked_last = False
                player = player_cls()
                shop_checked = False
                played = False
                raced = False
                riding_lap = None
                entered_coffee = False
                reward_checked = False
                result_before = None
                if count:
                    task.info_set('剩余领取次数', count-completed)
                else:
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
                if state.get('lap') is not None and state['lap'] != riding_lap:
                    riding_lap = state['lap']
                    task.info_set('骑术圈数（已识别）', f'{riding_lap}/2')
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
