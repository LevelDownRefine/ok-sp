"""国服 PC 侦探行令。仅输出已识别页签与黑色一键收取按钮。"""
from src.daily_flow.modules.reward_ui import Snapshot, Target
from src.daily_flow.modules.reward_cycle import RewardModule
from src.daily_flow.modules.pass_xp import read_pass_xp

TRACK, TASKS = 'pass_track', 'pass_tasks'
NEEDS = ('pass_title', 'pass_track_title', 'pass_tasks_title', 'pass_track_on', 'pass_tasks_on',
         'pass_track_tab', 'pass_tasks_tab', 'pass_lane', 'pass_free_check', 'pass_lock',
         'pass_daily', 'pass_done', 'pass_tick', 'pass_collect', 'pass_guard')


def marker(hit):
    return hit('pass_title', 92, 26, 204, 74) is not None


def read_pass(frame, task, hit):
    from src.daily_flow.modules.pc_ui import _red, page
    if frame.shape[:2] != (1080, 1920) or not marker(hit):
        return Snapshot()
    track = hit('pass_track_title', 94, 56, 184, 114)
    tasks = hit('pass_tasks_title', 94, 56, 184, 114)
    # 动机预览、转场、仅有页签的画面均不给出动作。
    if bool(track) == bool(tasks):
        return Snapshot()
    if not hit('pass_guard', 1574, 950, 1858, 1020):
        return Snapshot()  # 只检查右侧解锁按钮作布局参照，绝不输出该坐标。
    track_dot = _red(frame, 833, 28)
    tasks_dot = _red(frame, 923, 28)
    if track:
        if not (hit('pass_track_on', 743, 14, 847, 114, threshold=.84)
                and hit('pass_lane', 78, 366, 164, 460, threshold=.90)):
            return Snapshot()
        tab = hit('pass_tasks_tab', 850, 27, 931, 103, threshold=.86)
        active, other = TRACK, TASKS
        checked = bool(hit('pass_free_check', 226, 431, 303, 497, threshold=.86))
        locked_next = hit('pass_lock', 398, 393, 453, 451, threshold=.85)
        # 绶带和背景会动。核对固定徽章、下一档锁扣和当前等级卡，滑动中不提交。
        if not locked_next or abs(locked_next[0]-425) > 5:
            return Snapshot()
        positive = track_dot and not checked
        negative = not track_dot and checked
    else:
        if not (hit('pass_tasks_on', 831, 14, 935, 114, threshold=.84)
                and hit('pass_daily', 62, 414, 270, 489)):
            return Snapshot()
        tab = hit('pass_track_tab', 760, 25, 836, 102, threshold=.86)
        active, other = TASKS, TRACK
        weekly_dot = _red(frame, 407, 516)
        # 已见样本是当日四行已领、本周红点待收。单靠下方文字不提交。
        checked = all(hit('pass_done', 1642, y-29, 1740, y+29)
                      and hit('pass_tick', 1485, y-30, 1558, y+30, threshold=.86)
                      for y in (434, 548, 662, 776))
        positive = tasks_dot and weekly_dot and checked
        negative = not tasks_dot and not weekly_dot and checked
    if not tab:
        return Snapshot()
    xp = read_pass_xp(frame, task, bool(track))
    if xp is None:
        return Snapshot()
    button = hit('pass_collect', 1314, 950, 1498, 1025, threshold=.91)
    left = frame[973:1006, 1290:1335, :3].mean()
    right = frame[972:1005, 1475:1515, :3].mean()
    targets = [Target(other + '_tab', tab)]
    state = 'unknown'
    if positive and button and max(left, right) < 50:
        targets.append(Target(active + '_claim', button))
        state = 'ready'
    elif negative and not button and min(left, right) > 175:
        state = 'done'
    return page(active, targets, (state, *xp, track_dot, tasks_dot))


def verified(before, after):
    if (before.page not in (TASKS, TRACK) or before.page != after.page
            or len(before.payload) != 6 or len(after.payload) != 6
            or not before.target(before.page + '_claim') or after.target(after.page + '_claim')):
        return False
    state, level, xp, weekly, track_dot, tasks_dot = before.payload
    result, new_level, new_xp, new_weekly, new_track, new_tasks = after.payload
    if state != 'ready' or result != 'done':
        return False
    if before.page == TRACK:
        return track_dot and not new_track and before.payload[1:4] == after.payload[1:4]
    gain = (new_level-level)*1000 + new_xp-xp
    return tasks_dot and not new_tasks and gain > 0 and gain == new_weekly-weekly


class DetectiveModule(RewardModule):
    module_id, title, config_key, order = 'detective', '侦探行令', '侦探行令', 50
    mode, page = 'detective', TRACK
