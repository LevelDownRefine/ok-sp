"""国服 PC 侦探行令。仅输出已识别页签与黑色一键收取按钮。"""
from src.daily_flow.modules.reward_ui import Snapshot, Target
from src.daily_flow.modules.reward_cycle import RewardModule
from src.daily_flow.modules.pass_xp import read_pass_xp

TRACK, TASKS = 'pass_track', 'pass_tasks'
NEEDS = ('pass_title', 'pass_track_title', 'pass_tasks_title', 'pass_track_on', 'pass_tasks_on',
         'pass_track_tab', 'pass_tasks_tab', 'pass_lane', 'pass_free_check', 'pass_lock',
         'pass_daily', 'pass_done', 'pass_tick', 'pass_collect', 'pass_guard')


def marker(hit):
    return hit('pass_title', 92, 26, 204, 74, threshold=.75) is not None


def read_pass(frame, task, hit):
    from src.daily_flow.modules.pc_ui import _red, page
    if frame.shape[:2] != (1080, 1920) or not marker(hit):
        return Snapshot()
    track = hit('pass_track_title', 94, 56, 184, 114, threshold=.80)
    tasks = hit('pass_tasks_title', 94, 56, 184, 114, threshold=.78)
    # 动机预览、转场、仅有页签的画面均不给出动作。
    if bool(track) == bool(tasks):
        return Snapshot()
    if not hit('pass_guard', 1574, 950, 1858, 1020, threshold=.58):
        return Snapshot()  # 只检查右侧解锁按钮作布局参照，绝不输出该坐标。
    track_dot = _red(frame, 833, 28)
    tasks_dot = _red(frame, 923, 28)
    if track:
        if not (hit('pass_track_on', 743, 14, 847, 114, threshold=.84)
                and hit('pass_lane', 78, 366, 164, 460, threshold=.90)):
            return Snapshot()
        tab = hit('pass_tasks_tab', 850, 27, 931, 103, threshold=.86)
        active, other = TRACK, TASKS
    else:
        if not (hit('pass_tasks_on', 831, 14, 935, 114, threshold=.84)
                and hit('pass_daily', 62, 414, 270, 489)):
            return Snapshot()
        tab = hit('pass_track_tab', 760, 25, 836, 102, threshold=.86)
        active, other = TASKS, TRACK
    if not tab:
        return Snapshot()
    xp = read_pass_xp(frame, task, bool(track)) or (None, None, None)
    button = hit('pass_collect', 1314, 950, 1498, 1025, threshold=.91)
    left = frame[973:1006, 1290:1335, :3].mean()
    right = frame[972:1005, 1475:1515, :3].mean()
    targets = [Target(other + '_tab', tab)]
    state = proof = 'unknown'
    # 两个页签各自看原生黑色一键收取按钮。红点、其它任务行和经验不决定能否点。
    if button and max(left, right) < 50:
        targets.append(Target(active + '_claim', button))
        state, proof = 'ready', 'active_bulk'
    elif not button and min(left, right) > 175:
        state, proof = 'done', 'inactive_bulk'
    return page(active, targets, (state, *xp, track_dot, tasks_dot, proof))

def verified(before, after):
    if (before.page not in (TASKS, TRACK) or before.page != after.page
            or len(before.payload) not in (6, 7) or len(after.payload) != len(before.payload)
            or not before.target(before.page + '_claim') or after.target(after.page + '_claim')):
        return False
    if len(before.payload) == 7:
        # 实机两次相同的新帧必须证明同页黑色按钮已不可用。
        # 周经验已封顶或 OCR 缺字段时，不把经验不变当作失败/重试条件。
        return (before.payload[0] == 'ready' and after.payload[0] == 'done'
                and before.payload[6] == 'active_bulk' and after.payload[6] == 'inactive_bulk')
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
