"""希尔伯特旅馆 · 辉煌岁月。仅操作已识别的入口、战斗、免费选卡和战斗门。"""
from time import monotonic

from src.daily_flow import battle_mode
from src.daily_flow.activities import check_key_runtime
from src.daily_flow.estate_runner import FrameGate
from src.daily_flow.modules import combat, hotel_cards, hotel_door, hotel_entry, hotel_special
from src.daily_flow.modules.hotel_progress import HotelProgress
from src.daily_flow.modules.coffee_reward import _read
from src.daily_flow.modules.reward_ui import Feature, unique_hit
from src.vision import private_screenshot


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
    detector = combat.Player(extra_objective=boss)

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
    prepared = simple = registered = False
    last_simple_room = None
    previous = last_entry = last_problem = None
    turns = seeks = steps = scrolls = 0
    changed = monotonic()

    def propose(frame, hit, raw, reason):
        if raw is not None and raw != run.room:
            return None
        if reason == hotel_special.SOUVENIR_STOP:
            if run.room and (simple or registered):
                return hotel_special.free_souvenir(frame, task)
            return None
        if not run.room:
            action = hotel_entry.entry_action(frame, task, hit)
            if action and (action[0] == '第一房开启战斗' or
                           (action[1] == 'esc' and last_entry and last_entry[1] != 'esc')):
                return None
            return action
        if not (simple or registered):
            return None
        if raw == run.room:
            if not run.provisional and hotel_door.room_prompt(frame, task, progress=raw):
                return hotel_door.door_action(frame, task, verified_prompt=True) or ('寻找战斗门', 'right_small')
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
        if raw is not None and tier not in (None, 'I'):
            return '当前不是辉煌岁月简单难度 I，已停止。'
        if run.room or registered:
            return hotel_special.stop_reason(frame, task)
        return None

    while True:
        frame, hit = sample()
        raw, tier = hotel_door.room_evidence(frame, task)
        # 中途接手不能仅凭一帧识别到的 I；需与同一房号连续出现。
        if raw is not None and tier == 'I' and last_simple_room == raw:
            simple = True
        last_simple_room = raw if tier == 'I' else None
        if run.observe(raw):
            turns = seeks = steps = 0
            changed = monotonic()
            task.info_set('旅馆房间', f'{raw[0]}/{raw[1]}')
        if run.conflict:
            return '房号或总数与已确认进度不符，未继续输入。'
        # 找门会多次识别并短步调整；保持总上限，不因原地转向反复续期。
        if monotonic()-changed > (55 if turns or steps else 25):
            save = getattr(task, 'screenshot', None)
            if callable(save):
                guard()
                save(name='旅馆待接手', frame=private_screenshot(frame))
            if run.room and run.room[0] == run.room[1]:
                return '已读到末房，未核实成功结算或领奖。请检查当前界面。'
            if run.room and not (registered or simple):
                return '未确认辉煌岁月难度 I。请从旅馆大厅启动，或停在显示房间进度和难度的页面。'
            return '未确认旅馆下一步，已停止输入。请检查当前界面。'

        reason = stop_reason(frame, raw, tier)
        if reason and reason != hotel_special.SOUVENIR_STOP:
            if reason == last_problem:
                return reason
            last_problem = reason
            previous = None
            task.sleep(.12)
            continue
        last_problem = None

        action = propose(frame, hit, raw, reason)
        if not action:
            previous = None
            task.sleep(.12)
            continue
        label, target = action
        move = target in ('left', 'right', 'left_small', 'right_small', 'w')
        pending_battle = target == 'combat' and run.door_walked and not run.provisional
        if ((run.room and not move and not pending_battle and label in run.sent)
                or (not run.room and action == last_entry)):
            previous = None
            task.sleep(.12)
            continue
        signature = (raw, tier, action)
        if previous != signature:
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

        # 连续两帧已核对目标。转向和短步按最新帧执行，避免第三轮 OCR 让门的位置过期。
        matcher = hit
        if not move:
            current, matcher = sample()
            current_raw, current_tier = hotel_door.room_evidence(current, task)
            current_reason = stop_reason(current, current_raw, current_tier)
            if (current_reason != reason or
                    (current_raw, current_tier, propose(current, matcher, current_raw, current_reason)) != signature):
                run.candidate = current_raw
                task.sleep(.12)
                continue
        guard()

        if target == 'combat':
            if not prepared:
                mode = battle_mode.classify(matcher)
                if not mode or mode[0] != 'in_combat':
                    return '未确认简化战斗界面，未发送战斗按键。'
                prepared = True
            if pending_battle:
                run.begin_provisional()
            run.sent.add(label)
            task.info_set('战斗结果', combat.run_combat(task, native, lease, journal, extra_objective=boss,
                                                      allow_manual_skills=False))
        elif target == 'esc':
            native.send_reward_esc(guard)
        elif target == 'scroll':
            if scrolls >= 8:
                return '未找到旅馆入口，已停止滚动。'
            native.hotel_scroll(guard)
            scrolls += 1
        elif target == 'f':
            native.activity_keys(('f',), .06, guard)
        elif move:
            if turns >= 22 or steps >= 35 or (label == '寻找战斗门' and seeks >= 8):
                return '未确认换房进度，已停止移动。'
            if target == 'w':
                native.activity_keys(('w',), .12, guard)
                run.door_walked = True
                steps += 1
            else:
                native.training_turn(target, guard)
                turns += 1
                seeks += int(label == '寻找战斗门')
        elif isinstance(target, tuple):
            def before_click():
                guard()
                if label == '登记入住难度I' and getattr(native, 'point', None) is not None:
                    fresh, matches = sample()
                    if hotel_entry.entry_action(fresh, task, matches) != action:
                        raise RuntimeError('登记页或难度发生变化，未提交入住')
                    guard()
            native.click_client('hotel_'+label, target, before_click)
            if label == '登记入住难度I':
                registered = True
        else:
            return '未确认旅馆操作。'

        if run.room and not move:
            run.sent.add(label)
        elif not run.room:
            last_entry = None if target == 'scroll' else action
        task.info_set('旅馆操作', label)
        if not move:
            changed = monotonic()
        task.sleep(.20 if target != 'w' else .04)
