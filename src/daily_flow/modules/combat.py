"""国服 PC 单场战斗。局部视觉判定与独立短按控制。"""
from sys import exc_info
from threading import Event, Lock, Timer

import numpy as np

NEEDS = tuple('combat_' + k for k in (
    'clock', 'objective', 'boss', 'e_key', 'guard_hint', 'shift', 'lock_hint',
    'e_lit', 'q_key', 'q_lit', 'q_alt',
))
_Y, _X = np.ogrid[-45:46, -45:46]
_RADIUS = _X**2 + _Y**2
_RING = (_RADIUS > 35**2) & (_RADIUS < 44**2)
RECEIPT_WINDOW = .8
DONE_MARKS = ('objective_done', 'objective_done_1', 'objective_done_2',
              'objective_done_3', 'objective_done_4', 'objective_done_5')


def _ultimate_lit(frame, dx, dy):
    x, y = 1694+dx, 975+dy
    icon = frame[y-45:y+46, x-45:x+46, :3].astype(np.int16)
    # 本角色 Q 在演出后会更换图案。须同时命中模板、白色主体及分布在多侧的外环。
    if np.count_nonzero(icon[18:72, 18:72].min(axis=2) > 180) < 260:
        return False
    b, g, r = (icon[:, :, i] for i in range(3))
    orange = _RING & (r > 207) & (r-g > 44) & (g-b > 16)
    if np.count_nonzero(orange) < 120:
        return False
    return sum(np.count_nonzero(orange[a:a+45, b:b+45]) >= 12
               for a in (0, 46) for b in (0, 46)) >= 3


SINGLE = '允许无计时单目标（0/1）'
SINGLE_MARKS = ('single_active', 'single_active_alt', 'single_done', 'single_done_alt')
PARRY_MARKS = ('combat_parry_bright', 'combat_parry_dark')
PARRY_PARTS = ('combat_parry_icon', 'combat_parry_text')


def center_parry(hit):
    # 仅匹配固定的鼠标右键图标和下方文字，避开两者之间的角色衣服或火光。
    icon = hit(PARRY_PARTS[0], 947, 689, 973, 721, threshold=.90)
    if icon:
        text = hit(PARRY_PARTS[1], 940, 723, 981, 751, threshold=.75)
        if text and abs(icon[0]-text[0]) <= 5 and 22 <= text[1]-icon[1] <= 37:
            return True
    # 保留旧包中已确认的、同时包含图标和文字的亮底和暗底模板。
    return any(hit(name, 920, 668, 1001, 770, threshold=threshold)
               for name, threshold in zip(PARRY_MARKS, (.94, .88)))


def _timed_objective(hit):
    # 同一行的字在浅色天空前会加深描边。两种底色均须同时看到计时器。
    return (hit('combat_objective', 54, 235, 275, 308, threshold=.67)
            or hit('combat_objective_light', 54, 235, 275, 308, threshold=.78))


def training_visible(frame, hit):
    """历练入口和战斗循环共享同一套限时目标条件。"""
    if not hit('combat_clock', 870, 140, 999, 214, threshold=.74):
        return False
    if _timed_objective(hit):
        return bool(hit('combat_e_key', 1740, 870, 1855, 928, threshold=.71))
    if not hit('combat_boss', 54, 235, 275, 308, threshold=.80):
        return False
    # Boss 标题走战斗已有识别，仍需对齐的技能键和右侧操作提示；
    # 结算、异常页和演出优先，不把残留 HUD 当成新一场战斗。
    state = Player().step(frame, None, hit)
    return state['page'] == 'combat' and state.get('timed') is True


class Player:
    def __init__(self, prompts=None):
        # 只接受另行确认过的短时预警模板及其局部搜索区，不把常驻操作说明当成时机。
        self.prompts = {}
        for name, box in (prompts or {}).items():
            x, y, right, bottom = box
            if (name not in ('parry', 'dodge') or not all(type(n) is int for n in box)
                    or not (0 <= x < right <= 1920 and 0 <= y < bottom <= 1080)
                    or (right-x)*(bottom-y) > 256000):
                raise ValueError('战斗预警需指定已核实的局部区域')
            self.prompts[name] = tuple(box)

    def step(self, frame, task, hit):
        unknown = dict(page='unknown', label='未确认限时战斗', ultimate_ready=False,
                       skill_ready=False, parry=False, dodge=False)
        if (frame is None or len(frame.shape) != 3 or frame.shape[:2] != (1080, 1920)
                or frame.shape[2] < 3):
            return unknown

        def find(name, x, y, r, b, threshold):
            return hit('combat_'+name, x, y, r, b, threshold=threshold)

        # Optional local proof; this bundle does not invent these assets.
        for key, label in (('settlement', '已识别结算'), ('error', '已识别异常页'),
                           ('cinematic', '已识别技能演出')):
            if find(key, 700, 120, 1220, 600, .95):
                return dict(unknown, page=key, label=label)

        # Matched locally against a verified completion mark, not generic HUD text.
        if any(find(key, 54, 235, 395, 308, .97) for key in DONE_MARKS):
            return dict(unknown, page='settlement', label='已识别目标完成')

        # 单目标仅接受已观察到的完整标题和数字；不能从常驻按键提示推断正在战斗。
        timed = bool(find('clock', 870, 140, 999, 214, .74))
        if timed:
            if not (_timed_objective(hit)
                    or find('boss', 54, 235, 275, 308, .80)):
                return unknown
        else:
            if getattr(task, 'config', {}).get(SINGLE) is not True:
                return unknown
            def count_mark(keys):
                return any(find(k, 200, 243, 291, 298, .89) for k in keys)
            if count_mark(SINGLE_MARKS[2:]):
                return dict(unknown, page='settlement', label='单目标已完成，停止战斗')
            if not find('objective', 54, 235, 275, 308, .67) or not count_mark(SINGLE_MARKS[:2]):
                return unknown
        key = find('e_key', 1740, 870, 1855, 928, .71)
        if not key:
            return unknown
        dx, dy = key[0]-1768, key[1]-897
        if min(abs(dx), abs(dx-60)) > 8 or abs(dy) > 5:
            return unknown

        def right(name, box, threshold):
            x, y, r, b = box
            return find(name, x+dx, y+dy, min(1920, r+dx), b+dy, threshold)

        # 同步平移的两种 HUD 布局。右侧说明只能证明所处场景。
        lock_hint = right('lock_hint', (1780, 528, 1859, 571), .76)
        center = (getattr(task, 'config', {}).get(OPTIONAL['parry']) is True and center_parry(hit))
        if not (center or right('shift', (1767, 614, 1856, 655), .67)
                or right('shift_key', (1789, 608, 1860, 660), .80)
                or right('guard_hint', (1780, 568, 1859, 616), .73)
                or lock_hint):
            return unknown
        parry, dodge = (bool(name in self.prompts and find(name+'_prompt', *self.prompts[name], .94))
                         for name in ('parry', 'dodge'))
        # 简化模式时缓：必须是居中鼠标右键图案和「化解」提示。背景闪光不参与判断。
        parry |= center
        if parry and dodge:
            return unknown
        e = right('e_lit', (1775, 834, 1844, 909), .77)
        lit = frame[845+dy:899+dy, 1781+dx:1835+dx, :3].min(axis=2) > 180
        white = np.count_nonzero(lit)
        skill = bool(e and white > 220)
        # 图标漏检不等于冷却。较低阈值只用于交叉确认暗态，不能触发输入。
        skill_dim = bool(white <= 160 and (e or right('e_lit', (1775, 834, 1844, 909), .62)))
        alternate = right('q_alt', (1656, 922, 1738, 1019), .76)
        ultimate = bool(not alternate and _ultimate_lit(frame, dx, dy)
                        and right('q_key', (1639, 951, 1683, 1003), .76)
                        and right('q_lit', (1656, 922, 1738, 1019), .84))
        return dict(page='combat', label='限时战斗' if timed else '单目标战斗', timed=timed,
                    layout=(0 if abs(dx) <= 8 else 60), ultimate_ready=ultimate,
                    skill_ready=skill, skill_dim=skill_dim, ultimate_dim=bool(alternate),
                    lock_hint=bool(lock_hint), parry=parry, dodge=dodge)


ATTACK = '左键长按普攻'
LOCK_ONCE = '开场按一次中键锁敌（请从未锁定开始）'
OPTIONAL = {'parry': '右键格挡（时缓中央化解提示）', 'dodge': 'Shift 闪避（需本地预警模板）'}
KEYS = {'lock': ('middle', .05), 'parry': ('right', .045), 'dodge': ('shift', .045), 'ultimate_ready': ('q', .05),
        'skill_ready': ('e', .05), 'attack': ('left', .10)}


def prompt_regions(features, config):
    regions = {}
    for name, option in OPTIONAL.items():
        key = 'sp_auto_combat_'+name+'_prompt'
        if config.get(option) is not True:
            continue
        if name == 'parry' and any(all(features.feature_exists('sp_auto_'+k) for k in group)
                                   for group in (PARRY_PARTS, PARRY_MARKS)):
            continue
        if not features.feature_exists(key):
            raise RuntimeError('缺少已核验的预警模板：'+key)
        mark = features.feature_dict[key]
        x, y = round(mark.x), round(mark.y)
        if mark.width < 12 or mark.height < 12:
            raise RuntimeError('战斗预警模板过小')
        regions[name] = (max(0, x-18), max(0, y-18),
                         min(1920, x+round(mark.width)+18), min(1080, y+round(mark.height)+18))
    return regions


class Decision:
    """每个确认过的亮起状态仅触发一次。过场丢失 HUD 不视作技能重新就绪。"""
    def __init__(self):
        self.previous = None
        self.consumed = {}
        self.locked_until = {}
        self.until = 0
        self.opening = True

    def attempted(self, flag, now):
        if flag in SkillEvidence.FLAGS:
            self.locked_until[flag] = now + RECEIPT_WINDOW

    def next_action(self, state, config, now):
        if state['page'] != 'combat':
            self.previous = None
            # Missing HUD is not part of a continuous dark streak.
            self.consumed = dict.fromkeys(self.consumed, 0)
            return None
        previous, self.previous = self.previous, state
        if previous and any(state.get(k) != previous.get(k) for k in ('layout', 'timed')):
            self.consumed = dict.fromkeys(self.consumed, 0)
            return None
        for flag in tuple(self.consumed):
            dim = flag in OPTIONAL or state.get(flag.replace('_ready', '_dim')) is True
            if state[flag] or not dim or now < self.locked_until.get(flag, 0):
                self.consumed[flag] = 0
                continue
            self.consumed[flag] += 1
            if self.consumed[flag] >= 3:
                del self.consumed[flag]
        if not previous:
            return None
        # 常驻提示不能证明玩家尚未锁定。只响应用户显式要求的单次开场动作。
        if self.opening:
            self.opening = False
            if (config.get(LOCK_ONCE) is True and state.get('lock_hint') and previous.get('lock_hint')
                    and not any(state[k] for k in OPTIONAL)):
                self.until = now + .16
                return 'lock'
        for flag, option in (*OPTIONAL.items(), ('ultimate_ready', '大招 Q'), ('skill_ready', '技能 E')):
            if config.get(option) is not True or not state[flag]:
                continue
            if flag in self.consumed:
                if flag in OPTIONAL:
                    return None
                continue
            if not previous[flag] or (flag not in OPTIONAL and now < self.until):
                return None
            self.consumed[flag] = 0
            self.attempted(flag, now)
            self.until = now + (.40 if flag == 'ultimate_ready' else .16)
            return flag
        if config.get(ATTACK) is True and now >= self.until:
            return 'attack'
        return None


class SkillEvidence:
    """Dispatch and receipt are different. No release proof exists in this bundle."""
    FLAGS = {'ultimate_ready': '大招 Q', 'skill_ready': '技能 E'}

    def __init__(self):
        self.pending = {}
        self.attempts = dict.fromkeys(self.FLAGS, 0)
        self.unknown = dict.fromkeys(self.FLAGS, 0)

    def attempted(self, flag, now):
        if flag not in self.FLAGS:
            return
        if flag in self.pending:
            raise RuntimeError('同一技能仍在等待回执，未重复提交')
        self.attempts[flag] += 1
        self.pending[flag] = now

    def close(self, flag):
        if flag in self.pending:
            del self.pending[flag]
            self.unknown[flag] += 1

    def observe(self, state, now):
        for flag, started in tuple(self.pending.items()):
            if state['page'] != 'combat' or now-started >= RECEIPT_WINDOW:
                self.close(flag)

    def finish(self):
        for flag in tuple(self.pending):
            self.close(flag)

    def report(self):
        return '；'.join(f'{label}：尝试{self.attempts[flag]}，回执不明{self.unknown[flag]}，'
                         f'待核{int(flag in self.pending)}'
                         for flag, label in self.FLAGS.items())


def _controller(native, guard, on_attempt=None):
    # OK 的 _key_controller('left') 表示键盘左方向，左右鼠标复用其鼠标映射。
    import win32api
    import win32gui
    guard()
    native.point = None
    native.clickable()
    if any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (69, 81)):
        raise RuntimeError('检测到手动技能按键，停止战斗任务')
    def controller(button):
        if button not in ('left', 'right', 'middle'):
            pair = native._key_controller(button)
        else:
            from pynput import mouse
            pair = mouse.Controller(), native.get_mouse_button(button)
            pos = win32gui.GetCursorPos()
            x, y = win32gui.ScreenToClient(native.target, pos)
            if (win32gui.WindowFromPoint(pos) != native.target
                    or not (0 <= x < native.size[0] and 0 <= y < native.size[1])):
                raise RuntimeError('鼠标不在游戏客户区，停止战斗任务')
        guard()
        if on_attempt:
            on_attempt()
        return pair
    return controller


def send_action(native, flag, guard, *, on_attempt=None):
    from src.daily_flow.activities import hold_keys
    key, seconds = KEYS[flag]
    hold_keys(_controller(native, guard, on_attempt), (key,), seconds, guard)


class AttackHold:
    """仅在新帧持续确认普攻时延长按住时间。失去新帧时由独立计时器松键。"""
    def __init__(self, timer_factory=Timer):
        self.timer_factory = timer_factory
        self.lock = Lock()
        self.release_call = None
        self.timer = None
        self.error = None
        self.starting = False
        self.restart_at = 0
        self.renew_until = 0

    def start(self, native, guard):
        from time import monotonic
        guard()
        with self.lock:
            if self.error:
                raise RuntimeError('普攻释放失败，停止战斗任务') from self.error
            if self.starting or monotonic() < self.restart_at:
                return False
            if self.release_call is not None:
                self.renew_until = monotonic() + KEYS['attack'][1]
                return False
            self.renew_until = 0
            device, code = _controller(native, guard)('left')
            release = lambda: device.release(code)
            expired = Event()
            def expire():
                expired.set()
                with self.lock:
                    if self.release_call is not release:
                        return
                    remaining = self.renew_until - monotonic()
                    if remaining > 0 and not self.starting:
                        try:
                            follow = self.timer_factory(remaining, expire, args=())
                            follow.daemon = True
                            self.timer = follow
                            follow.start()
                            return
                        except Exception as error:
                            self.error = error
                    self._release_locked(release)
            timer = self.timer_factory(KEYS['attack'][1], expire, args=())
            timer.daemon = True
            self.timer = timer
            self.starting = True
        dispatched = completed = False
        try:
            timer.start()
            guard()
            with self.lock:
                if expired.is_set() or self.timer is not timer:
                    return False
                self.release_call = release
                dispatched = True
            # 后端可能阻塞。不要持锁调用，否则计时线程也无法尝试松键。
            device.press(code)
            completed = True
            return True
        finally:
            with self.lock:
                self.starting = False
                if not dispatched:
                    if self.timer is timer:
                        self.timer = None
                        timer.cancel()
                elif not completed or self.release_call is None:
                    # 若按下调用晚于计时器的松键返回，需在调用结束后再次确保松键。
                    self.release_call = release
                    self._release_locked(release)

    def _release_locked(self, expected=None):
        from time import monotonic
        if self.release_call is None or (expected is not None and expected is not self.release_call):
            return
        release = self.release_call
        timer, self.timer = self.timer, None
        try:
            release()
        except Exception as error:
            self.error = error
        else:
            self.release_call = None
            self.restart_at = monotonic() + .035
        finally:
            if timer is not None:
                timer.cancel()

    def stop(self):
        with self.lock:
            if self.starting and self.release_call is None:
                self.timer = None
            self._release_locked()
            if self.release_call is not None:
                # Retry only the same owned release, never another press.
                self._release_locked()
        self.check()

    def check(self):
        with self.lock:
            if self.error:
                raise RuntimeError('普攻释放失败，停止战斗任务') from self.error


def run_combat(task, native, lease, journal, *, training=False, runtime_guard=None):
    from time import monotonic
    from src.daily_flow.activities import check_key_runtime
    from src.daily_flow.estate_runner import FrameGate
    from src.daily_flow.modules.reward_ui import Feature, unique_hit
    gate, decision, evidence = FrameGate(), Decision(), SkillEvidence()
    features = task.executor.feature_set
    player = None
    deadline = monotonic() + min(900, max(10, int(task.config['总超时（秒）'])))
    last_seen = monotonic()
    entered = False
    first_mode = None
    total = 0
    parries = 0
    attacks = held_frames = 0
    lost = False
    prompts = 0
    previous_prompt = False

    def guard():
        if runtime_guard is not None:
            runtime_guard()
        exit_policy = getattr(task, 'check_exit_policy', None)
        if exit_policy is not None:
            exit_policy()
        lease.assert_valid()
        check_key_runtime(task)
        if monotonic() >= deadline:
            raise RuntimeError('限时战斗任务达到总超时')
        native.check()

    attack_hold = AttackHold()
    previous_frame = None
    last_report = None
    previous_settlement = None
    try:
        while True:
            guard()
            attack_hold.check()
            frame = gate.accept(task.next_frame(), task.executor)
            if frame is previous_frame:
                raise RuntimeError('重复的画面对象，停止输入')
            previous_frame = frame
            if (frame.shape[:2] != (1080, 1920) or native.size != (1920, 1080)
                    or task.executor.method.hwnd_window is not native.hwnd_window
                    or native.hwnd_window.hwnd != native.target):
                raise RuntimeError('战斗窗口或客户区发生变化')
            if player is None:
                if not features.check_size(frame) or not all(features.feature_exists('sp_auto_'+k) for k in NEEDS):
                    raise RuntimeError('缺少本地限时战斗模板')
                if task.config.get(SINGLE) is True and not all(
                        features.feature_exists('sp_auto_combat_'+k) for k in SINGLE_MARKS):
                    raise RuntimeError('单目标战斗模板不完整')
                player = Player(prompt_regions(features, task.config))

            def hit(name, x, y, r, b, threshold=.90):
                feature = Feature('sp_auto_'+name, (x/1920, y/1080, r/1920, b/1080))
                return unique_hit(frame, features, feature, threshold)

            state = player.step(frame, task, hit)
            guard()
            now = monotonic()
            evidence.observe(state, now)
            if state['page'] == 'error':
                if training:
                    raise RuntimeError(state['label'] + '，未继续寻找历练奖励')
                return state['label'] + '，已停止单场任务'
            settlement = state['label'] if state['page'] == 'settlement' else None
            if settlement:
                # 第一帧即停止输入，给第二张新帧确认结算。偶发误识别不会直接结束本场。
                attack_hold.stop()
                decision.next_action(state, task.config, now)
                if previous_settlement == settlement:
                    return settlement + '，已停止单场任务'
                previous_settlement = settlement
                task.sleep(.065)
                continue
            previous_settlement = None
            if state['page'] == 'combat':
                if state['parry'] and not previous_prompt:
                    prompts += 1
                    task.info_set('化解提示段数', prompts)
                previous_prompt = state['parry']
            action = decision.next_action(state, task.config, now)
            if action != 'attack':
                attack_hold.stop()
            if state['page'] == 'combat':
                if not entered:
                    first_mode = state.get('timed')
                    task.info_set('状态', state.get('label', '限时战斗'))
                elif first_mode != state.get('timed'):
                    return '战斗目标类型发生变化，停止当前场次'
                entered = True
                last_seen = now
                if lost:
                    task.info_set('战斗识别', '已恢复')
                    lost = False
            elif training and entered and hit('combat_clock', 870, 140, 999, 214, .74):
                # 此帧没有足够信息操作，但倒计时仍在，不可提前去找奖励。
                last_seen = now
                if not lost:
                    task.info_set('战斗识别', '计时仍在，已松键等候战斗提示恢复')
                    lost = True
            elif now-last_seen > ((12 if training else 6) if entered else 45):
                return f'战斗画面消失，已停止。共操作 {total} 次' if entered else '未确认战斗，未发送输入'
            if action:
                journal.assert_clear()
                started = False
                if action == 'attack':
                    started = attack_hold.start(native, guard)
                    attacks += int(started)
                    held_frames += 1
                    total += int(started)
                else:
                    def attempted():
                        stamp = monotonic()
                        evidence.attempted(action, stamp)
                        decision.attempted(action, stamp)
                    send_action(native, action, guard, on_attempt=attempted)
                    total += 1
                    if action == 'parry':
                        parries += 1
                        task.info_set('右键派发次数', parries)
                if action != 'attack' or (total == 1 and started):
                    task.info_set('上次操作意图', {'lock': '中键锁敌', 'attack': '左键普攻', 'parry': '右键格挡', 'dodge': 'Shift 闪避',
                                             'ultimate_ready': '大招 Q', 'skill_ready': '技能 E'}[action])
            report = evidence.report()
            if report != last_report:
                last_report = report
                task.info_set('技能回执', report)
            task.sleep(.02 if state['page'] == 'combat' else .065)
    finally:
        had_error = exc_info()[0] is not None
        try:
            attack_hold.stop()
        except RuntimeError:
            task.info_set('普攻释放', '曾发生释放异常，已停止后续输入；请核对按键状态')
            if not had_error:
                raise
        finally:
            evidence.finish()
            task.info_set('普攻统计', f'左键按下 {attacks} 次，长按请求 {held_frames} 帧，未核验伤害')
            task.info_set('技能回执', evidence.report())
            task.info_set('格挡统计', f'提示 {prompts} 段，右键派发 {parries} 次，格挡结果未核验')
