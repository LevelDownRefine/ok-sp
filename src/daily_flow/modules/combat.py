"""国服 PC 限时战斗提示。局部视觉判定与独立短按控制。"""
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
        return dict(page='combat', label='限时战斗', ultimate_ready=ultimate,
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
            return None
        previous, self.previous = self.previous, state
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


def send_action(native, flag, guard):
    # OK 的 _key_controller('left') 表示键盘左方向，左右鼠标复用其鼠标映射。
    from src.daily_flow.activities import hold_keys
    import win32api
    import win32gui
    key, seconds = KEYS[flag]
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
        return pair
    hold_keys(controller, (key,), seconds, guard)


def run_combat(task, native, lease, journal):
    from time import monotonic
    from src.daily_flow.activities import check_key_runtime
    from src.daily_flow.estate_runner import FrameGate
    from src.daily_flow.modules.reward_ui import Feature, unique_hit
    gate, decision = FrameGate(), Decision()
    features = task.executor.feature_set
    player = None
    deadline = monotonic() + min(900, max(10, int(task.config['总超时（秒）'])))
    last_seen = monotonic()
    entered = False
    total = 0

    def guard():
        lease.assert_valid()
        check_key_runtime(task)
        if monotonic() >= deadline:
            raise RuntimeError('限时战斗任务达到总超时')
        native.check()

    while True:
        guard()
        frame = gate.accept(task.next_frame(), task.executor)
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
        action = decision.next_action(state, task.config, now)
        if state['page'] == 'combat':
            if not entered:
                task.info_set('状态', '限时战斗')
            entered = True
            last_seen = now
        elif now-last_seen > (6 if entered else 12):
            return f'战斗画面消失，已停止。共操作 {total} 次' if entered else '未确认限时战斗，未发送输入'
        if action:
            journal.assert_clear()
            send_action(native, action, guard)
            total += 1
            if action != 'attack' or total == 1:
                task.info_set('上次操作', {'attack': '普攻', 'parry': '化解', 'dodge': '闪避',
                                         'ultimate_ready': '大招 Q', 'skill_ready': '技能 E'}[action])
        task.sleep(.02 if state['page'] == 'combat' else .065)
