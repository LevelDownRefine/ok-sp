"""国服 PC 限时战斗提示。局部视觉判定与独立短按控制。"""
from sys import exc_info
from threading import Lock, Timer

import numpy as np

NEEDS = tuple('combat_' + k for k in (
    'clock', 'objective', 'boss', 'e_key', 'guard_hint', 'shift', 'lock_hint',
    'e_lit', 'q_key', 'q_lit', 'q_alt',
))
_Y, _X = np.ogrid[-45:46, -45:46]
_RADIUS = _X**2 + _Y**2
_RING = (_RADIUS > 35**2) & (_RADIUS < 44**2)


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
        if find('objective_done', 54, 235, 395, 308, .97):
            return dict(unknown, page='settlement', label='已识别目标完成')

        # 结束时技能栏可能仍在。计时器与目标标题缺一即停止。
        if not find('clock', 870, 140, 999, 214, .74):
            return unknown
        if not (find('objective', 54, 235, 275, 308, .67)
                or find('boss', 54, 235, 275, 308, .80)):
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
        if not (right('shift', (1767, 614, 1856, 655), .67)
                or right('guard_hint', (1780, 568, 1859, 616), .73)
                or right('lock_hint', (1780, 528, 1859, 571), .76)):
            return unknown
        parry, dodge = (bool(name in self.prompts and find(name+'_prompt', *self.prompts[name], .94))
                         for name in ('parry', 'dodge'))
        if parry and dodge:
            return unknown
        e = right('e_lit', (1775, 834, 1844, 909), .77)
        lit = frame[845+dy:899+dy, 1781+dx:1835+dx, :3].min(axis=2) > 180
        skill = bool(e and np.count_nonzero(lit) > 220)
        ultimate = bool(_ultimate_lit(frame, dx, dy)
                        and right('q_key', (1639, 951, 1683, 1003), .76)
                        and right('q_lit', (1656, 922, 1738, 1019), .84)
                        and not right('q_alt', (1656, 922, 1738, 1019), .76))
        return dict(page='combat', label='限时战斗', layout=(0 if abs(dx) <= 8 else 60), ultimate_ready=ultimate,
                    skill_ready=skill, parry=parry, dodge=dodge)


ATTACK = '已确认普攻为鼠标左键'
OPTIONAL = {'parry': '化解（需本地预警模板）', 'dodge': '闪避（需本地预警模板）'}
KEYS = {'parry': ('right', .045), 'dodge': ('shift', .045), 'ultimate_ready': ('q', .05),
        'skill_ready': ('e', .05), 'attack': ('left', .10)}


def prompt_regions(features, config):
    regions = {}
    for name, option in OPTIONAL.items():
        key = 'sp_auto_combat_'+name+'_prompt'
        if config.get(option) is not True:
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
        self.until = 0

    def next_action(self, state, config, now):
        if state['page'] != 'combat':
            self.previous = None
            # Missing HUD is not part of a continuous dark streak.
            self.consumed = dict.fromkeys(self.consumed, 0)
            return None
        previous, self.previous = self.previous, state
        if previous and state.get('layout') != previous.get('layout'):
            self.consumed = dict.fromkeys(self.consumed, 0)
            return None
        for flag in tuple(self.consumed):
            self.consumed[flag] = 0 if state[flag] else self.consumed[flag]+1
            if self.consumed[flag] >= 3:
                del self.consumed[flag]
        if not previous:
            return None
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
            self.close(flag)
        self.attempts[flag] += 1
        self.pending[flag] = now

    def close(self, flag):
        if flag in self.pending:
            del self.pending[flag]
            self.unknown[flag] += 1

    def observe(self, state, now):
        for flag, started in tuple(self.pending.items()):
            if state['page'] != 'combat' or now-started >= .8:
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
        if button not in ('left', 'right'):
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
    """Opt-in short pulse, checked at next frame, with independent release fuse."""
    def __init__(self, timer_factory=Timer):
        self.timer_factory = timer_factory
        self.lock = Lock()
        self.release_call = None
        self.timer = None
        self.error = None

    def start(self, native, guard):
        with self.lock:
            if self.error:
                raise RuntimeError('普攻释放失败，停止战斗任务') from self.error
            if self.release_call is not None:
                return False
            device, code = _controller(native, guard)('left')
            release = lambda: device.release(code)
            self.release_call = release
            try:
                device.press(code)
                self.timer = self.timer_factory(KEYS['attack'][1], self._release, args=(release,))
                self.timer.daemon = True
                self.timer.start()
                return True
            except BaseException:
                self._release_locked(release)
                raise

    def _release_locked(self, expected=None):
        if self.release_call is None or (expected is not None and expected is not self.release_call):
            return
        release = self.release_call
        if self.timer:
            self.timer.cancel()
            self.timer = None
        try:
            release()
        except Exception as error:
            self.error = error
        else:
            self.release_call = None

    def _release(self, expected=None):
        with self.lock:
            self._release_locked(expected)

    def stop(self):
        with self.lock:
            self._release_locked()
            if self.release_call is not None:
                # Retry only the same owned release, never another press.
                self._release_locked()
        self.check()

    def check(self):
        with self.lock:
            if self.error:
                raise RuntimeError('普攻释放失败，停止战斗任务') from self.error


def run_combat(task, native, lease, journal):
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
    total = 0

    def guard():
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
                player = Player(prompt_regions(features, task.config))

            def hit(name, x, y, r, b, threshold=.90):
                feature = Feature('sp_auto_'+name, (x/1920, y/1080, r/1920, b/1080))
                return unique_hit(frame, features, feature, threshold)

            state = player.step(frame, task, hit)
            guard()
            now = monotonic()
            evidence.observe(state, now)
            if state['page'] in ('settlement', 'error'):
                return state['label'] + '，已停止单场任务'
            action = decision.next_action(state, task.config, now)
            if action != 'attack':
                attack_hold.stop()
            if state['page'] == 'combat':
                if not entered:
                    task.info_set('状态', '限时战斗')
                entered = True
                last_seen = now
            elif now-last_seen > (6 if entered else 12):
                return f'战斗画面消失，已停止。共操作 {total} 次' if entered else '未确认限时战斗，未发送输入'
            if action:
                journal.assert_clear()
                if action == 'attack':
                    total += int(attack_hold.start(native, guard))
                else:
                    send_action(native, action, guard, on_attempt=lambda: evidence.attempted(action, monotonic()))
                    total += 1
                if action != 'attack' or total == 1:
                    task.info_set('上次操作意图', {'attack': '普攻', 'parry': '化解', 'dodge': '闪避',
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
            task.info_set('技能回执', evidence.report())
