"""希尔伯特旅馆 · 辉煌岁月。仅操作已识别的入口、战斗、免费选卡和战斗门。"""
from time import monotonic

from src.daily_flow import battle_mode
from src.daily_flow.activities import check_key_runtime
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules import combat, hotel_cards, hotel_difficulty, hotel_door, hotel_entry, hotel_special
from src.daily_flow.modules.hotel_progress import HotelProgress
from src.daily_flow.modules.coffee_reward import _read
from src.daily_flow.modules.reward_ui import Feature, unique_hit
from src.vision import private_screenshot

ROOM_WALK_SECONDS = 8.
WALK_SECONDS = 6.


class _ChangedBeforeClick(Exception):
    """鼠标移到目标后画面改变，尚未点击。"""


def _walk(native, guard, track, action, seconds):
    """按住 W 时只取有时限的新帧；任何异常都由 hold_keys 的退出栈松键。"""
    gate = FrameGate()
    reason = '达到本段时限'

    def release():
        nonlocal reason
        live = native.capture.get_frame_for_probe(.080)
        if live is None:
            reason = '取帧超时'
            return True
        frame = gate.accept(live, client_size=native.size)
        if track.follow(frame, walking=True) != action:
            reason = track.reason or '门标偏离'
            return True
        return False

    native.activity_keys(('w',), seconds, guard, release_when=release)
    return reason


def _reacquire(task, sample, track, action, reason):
    """松键后短暂等待特效消退；只有连续两帧重新确认原目标才能恢复。"""
    transient = ('门标失配', '门标图案未确认')
    if reason not in (*transient, '取帧超时') or track.portal:
        return False
    start = monotonic()
    matched = False
    while monotonic()-start < .65:
        task.sleep(.03)
        current = track.follow(sample()[0])
        if current == action:
            if matched and (reason == '取帧超时' or monotonic()-start >= .32):
                return monotonic()-start < .7
            matched = True
        elif current or track.reason not in transient:
            return False
        else:
            matched = False
    return False


def _same_step(old, new):
    if not old or old[:2] != new[:2]:
        return False
    if old[3:] != new[3:]:
        return False
    a, b = old[2], new[2]
    if a == b:
        return True
    # 允许同一活动行 OCR 框浮动，最终使用新帧坐标。
    return (a and b and a[0] == b[0] == '选择希尔伯特旅馆'
            and all(abs(x-y) <= 8 for x,y in zip(a[1], b[1])))


class BossObjective:
    """只有已见计时器且普通目标都未命中时，才核对旅馆首领文字。"""
    def __init__(self, task):
        self.task = task
        self.last = None
        self.checked = -1.

    def __call__(self, frame):
        import cv2
        now = monotonic()
        line = frame[249:291, 72:260, :3]
        if self.last is not None and now - self.checked < 2:
            if cv2.matchTemplate(line, self.last, cv2.TM_CCOEFF_NORMED)[0,0] > .78:
                return True
        if now - self.checked < .4:
            return False
        self.checked = now
        self.last = None
        title = ''.join(_read(frame, self.task, 45,238,390,315))
        if title == '击败雷可司·督察':
            self.last = line.copy()
            return True
        return False


def run_hotel(task, native, lease, journal):
    gate = FrameGate()
    features = task.executor.feature_set
    boss = BossObjective(task)
    detector = combat.Player(extra_objective=boss, timed_only=True)

    def guard():
        lease.assert_valid()
        check_key_runtime(task)
        task.check_exit_policy()
        native.check()
        journal.assert_clear()

    def sample():
        guard()
        frame = gate.accept(task.next_frame(), task.executor, client_size=native.size)
        if (task.executor.method.hwnd_window is not native.hwnd_window
                or native.hwnd_window.hwnd != native.target):
            raise RuntimeError('旅馆任务窗口发生变化')
        def hit(key,x,y,r,b,threshold=.90):
            spec = Feature('sp_auto_'+key, (x/1920,y/1080,r/1920,b/1080))
            return unique_hit(frame,features,spec,threshold)
        return frame, hit

    run = HotelProgress()
    prepared = authorized = registered = False
    expected = hotel_difficulty.target(task.config, None)
    last_tier_room = None
    previous = last_entry = last_problem = None
    turns = seeks = steps = scrolls = misses = 0
    remaining_walk = ROOM_WALK_SECONDS
    retries = {}
    last_sent = {}
    missing_mode = False
    changed = monotonic()

    def stop(message):
        task.info_set('旅馆停止', message)
        save = getattr(task, 'screenshot', None)
        if callable(save):
            guard()
            save(name='旅馆待接手', frame=private_screenshot(frame))
        return message

    def propose(frame, hit, raw, reason):
        if raw is not None and raw != run.room:
            return None
        if reason == hotel_special.SOUVENIR_STOP:
            if run.room and authorized:
                return hotel_special.free_souvenir(frame, task)
            return None
        if not run.room:
            if registered:
                return None  # 已提交，等待载入。禁止再次点击登记或返回入口。
            action = hotel_entry.entry_action(frame, task, hit)
            if action and (action[0] == '第一房开启战斗' or
                           (action[1] == 'esc' and last_entry and last_entry[1] != 'esc')):
                return None
            return action
        if not authorized:
            return None
        if raw == run.room:
            if not run.provisional and hotel_door.room_prompt(frame, task, progress=raw):
                return (hotel_door.door_action(frame, task, verified_prompt=True, track=track)
                        or ('寻找战斗门', 'right_small'))
            if not run.door_walked and hotel_entry.room_start(frame, task):
                return '开启旅馆战斗', 'f'
        cards = hotel_cards.cards_action(frame, task)
        if cards and (not run.door_walked or run.provisional):
            return cards
        if detector.step(frame, task, hit)['page'] == 'combat':
            if not run.door_walked or (raw is None and run.room[0] < run.room[1]):
                return '旅馆战斗', 'combat'
        return None

    def stop_reason(frame, raw, tier):
        if raw is not None and expected is None:
            return '房间内无法核实最高已解锁档，请从旅馆大厅或登记页启动。'
        if raw is not None and tier not in (None, expected):
            return f'当前显示难度 {tier}，与目标难度 {expected} 不符，已停止。'
        if run.room or registered:
            return hotel_special.stop_reason(frame, task)
        return None

    def signature_for(frame, raw, tier, action):
        names = None
        if action and action[0] == '选择礼宾卡' and '确认礼宾卡' in run.sent:
            names = hotel_cards.courtesy_names(frame, task)
        return raw, tier, action, names

    while True:
        frame, hit = sample()
        raw, tier = hotel_door.room_evidence(frame, task)
        # 中途接手必须在同一房号连续核实难度；登记后暂时漏读可沿用已复核的目标。
        if raw and expected and tier == expected and last_tier_room == raw:
            authorized = True
        last_tier_room = raw if expected and tier == expected else None
        if run.observe(raw):
            turns = seeks = steps = 0
            remaining_walk = ROOM_WALK_SECONDS
            if not run.sent:
                retries.clear()
                last_sent.clear()
            changed = monotonic()
            task.info_set('旅馆房间', f'{raw[0]}/{raw[1]}')
        if run.conflict:
            return stop('房号或总数与已确认进度不符，未继续输入。')
        # 找门保持总上限，不因原地转向反复续期。
        loading = (registered and not run.room) or (run.door_walked and raw is None)
        if monotonic()-changed > (55 if turns or steps or loading else 25):
            if missing_mode:
                return stop('未确认简化战斗界面，未发送战斗按键。请先开启简化模式。')
            if registered and not run.room:
                return stop('已点击登记入住，未核实房间进度，未重复提交。')
            if run.room and run.room[0] == run.room[1]:
                return stop('已读到末房，未核实成功结算或领奖。请检查当前界面。')
            if run.room and not authorized:
                return stop(f'未确认辉煌岁月难度 {expected}。请从旅馆大厅或显示房间进度和难度的页面启动。')
            return stop('未确认旅馆下一步，已停止输入。请检查当前界面。')

        reason = stop_reason(frame, raw, tier)
        if reason and reason != hotel_special.SOUVENIR_STOP:
            if reason == last_problem:
                return stop(reason)
            last_problem = reason
            previous = None
            task.sleep(.12)
            continue
        last_problem = None

        track = hotel_door.DoorTrack()
        action = propose(frame, hit, raw, reason)
        if not action:
            previous = None
            misses += 1
            if misses == 3:
                stage = '等待房间进度' if loading else '等待页面稳定'
                task.info_set('旅馆复核', f'{stage}，房间={run.room}，难度={tier or "未读到"}')
            task.sleep(.12)
            continue
        misses = 0
        label, target = action
        move = target in ('left', 'right', 'left_small', 'right_small', 'w')
        pending_battle = target == 'combat' and run.door_walked and not run.provisional
        signature = signature_for(frame, raw, tier, action)
        next_group = label == '选择礼宾卡' and '确认礼宾卡' in run.sent
        if next_group and not run.new_courtesy(signature[3]):
            previous = None
            task.sleep(.12)
            continue
        repeated = ((run.room and not move and not pending_battle and label in run.sent)
                    or (not run.room and last_entry and label == last_entry[0]))
        # 只重试明确仍停在原页的无消费操作。确认、登记、旅行、返回均不可重复派发。
        retryable = (label in ('打开城中大事', '选择希尔伯特旅馆', '选择辉煌岁月层级',
                                '进入希尔伯特旅馆', '开启旅馆战斗') or label.startswith('选择难度'))
        if repeated and not next_group and (not retryable or retries.get(label, 0) >= 3
                         or monotonic() - last_sent[label] < 2):
            previous = None
            task.sleep(.12)
            continue
        if not _same_step(previous, signature):
            previous = signature
            task.sleep(.09)
            continue
        previous = None

        if not run.room and not prepared and label in ('打开主菜单', '打开城中大事'):
            if not battle_mode.available():
                return '缺少简化战斗设置模板，未进入旅馆。'
            battle_mode.ensure_simple(task, native, lease, journal)
            prepared = True
            changed = monotonic()
            continue

        # 连续两帧已核对目标。转向和前进用局部跟踪复查，避免第三轮 OCR 让门的位置过期。
        matcher = hit
        if not move and target not in ('scroll', 'combat'):
            current, matcher = sample()
            current_raw, current_tier = hotel_door.room_evidence(current, task)
            current_reason = stop_reason(current, current_raw, current_tier)
            latest = propose(current, matcher, current_raw, current_reason) if current_reason == reason else None
            if not _same_step(signature, signature_for(current, current_raw, current_tier, latest)):
                run.candidate = current_raw
                task.sleep(.12)
                continue
            action = latest
            label, target = action
        guard()

        if target == 'combat':
            if not prepared:
                mode = battle_mode.classify(matcher)
                if not mode or mode[0] != 'in_combat':
                    missing_mode = True
                    task.sleep(.12)
                    continue
                missing_mode = False
                prepared = True
            if pending_battle:
                run.begin_provisional()
                retries.clear()
                last_sent.clear()
            # 子循环还会自行重新核对战斗 HUD，再开始按键。
            result = combat.run_combat(task, native, lease, journal, extra_objective=boss,
                                       allow_manual_skills=False, hotel=True)
            task.info_set('战斗结果', result)
        elif target == 'esc':
            native.send_reward_esc(guard)
        elif target == 'scroll':
            if scrolls >= 8:
                return stop('未找到旅馆入口，已停止滚动。')
            moved = native.hotel_scroll(guard, min(3, 8-scrolls),
                                        lambda: hotel_entry.same_event_list(frame, sample()[0]))
            if not moved:
                task.sleep(.08)
                continue
            scrolls += moved
        elif target == 'f':
            native.activity_keys(('f',), .06, guard)
        elif move:
            if turns >= 22 or steps >= 35 or remaining_walk <= 0 or (label == '寻找战斗门' and seeks >= 8):
                return stop('未确认换房进度，已停止移动。')
            if label == '寻找战斗门':
                native.training_turn(target, guard)
                turns += 1
                seeks += 1
            else:
                # 起步前复查最新帧。微调后同一门标须连续两帧指向同一动作。
                if track.follow(sample()[0]) != action:
                    task.sleep(.04)
                    continue
                for attempt in range(4):
                    label, target = action
                    if target == 'w':
                        started = monotonic()
                        why = _walk(native, guard, track, action, min(WALK_SECONDS, remaining_walk))
                        elapsed = monotonic()-started
                        remaining_walk -= max(.12, elapsed)
                        run.door_walked = True
                        steps += 1
                        task.info_set('旅馆连续前进', f'{elapsed:.2f} 秒，{why}，本房剩余 {max(0,remaining_walk):.2f} 秒')
                        if (attempt < 3 and remaining_walk > 0 and steps < 35
                                and _reacquire(task, sample, track, action, why)):
                            continue
                        break
                    native.training_turn(target, guard)
                    turns += 1
                    if turns >= 22 or attempt == 3:
                        break
                    task.sleep(.11)
                    action = track.follow(sample()[0], turning=True)
                    if not action:
                        break
                    task.sleep(.035)
                    if track.follow(sample()[0]) != action:
                        break
        elif isinstance(target, tuple):
            registering = label.startswith('登记入住难度')
            if label == '确认礼宾卡':
                run.courtesy.append(hotel_cards.courtesy_names(current, task))
            def before_click():
                guard()
                if registering and getattr(native, 'point', None) is not None:
                    fresh, matches = sample()
                    if hotel_entry.entry_action(fresh, task, matches) != action:
                        raise _ChangedBeforeClick
                    guard()
            try:
                native.click_client('hotel_'+label, target, before_click)
            except _ChangedBeforeClick:
                task.info_set('旅馆复核', '登记页或难度发生变化，未点击，重新识别')
                task.sleep(.12)
                continue
            if registering:
                expected = label.removeprefix('登记入住难度')
                registered = authorized = True
                task.info_set('旅馆目标难度', expected)
            if next_group:
                run.sent.discard('确认礼宾卡')
                repeated = False
        else:
            return stop('未确认旅馆操作。')

        if run.room and not move:
            run.sent.add(label)
        elif not run.room:
            last_entry = None if target == 'scroll' else action
        task.info_set('旅馆操作', label)
        if not move:
            last_sent[label] = monotonic()
            if repeated:
                retries[label] = retries.get(label, 0) + 1
                task.info_set('旅馆重试', f'{label} {retries[label]}/3')
            else:
                changed = last_sent[label]
        task.sleep(.04 if target == 'w' else .12 if move else .20)
