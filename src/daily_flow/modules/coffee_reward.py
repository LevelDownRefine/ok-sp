"""咖啡工坊结算。仅在本轮预算和授权范围内允许一次提交。"""
from dataclasses import dataclass
import re
from unicodedata import normalize

from src.daily_flow.contracts import ActionPlan

COST = 20
AMOUNT = 20000


def claim_allowed(config, budget, cost):
    """只认本轮领取次数，禁止旧开关、非整笔余额或超出次数的金额触发消费。"""
    count = config.get('领取次数', 0)
    return (type(count) is int and 1 <= count <= 10
            and type(budget) is int and 0 < budget <= count * cost and budget % cost == 0)


@dataclass(frozen=True)
class Reward:
    state: str
    energy: int
    cost: int
    point: tuple[int, int] | None
    amount: int


def _read(frame, task, x, y, r, b):
    import cv2
    crop = cv2.resize(frame[y:b, x:r, :3], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    words = task.ocr(frame=crop, threshold=.75, log=False, screenshot=False)
    return tuple(''.join(normalize('NFKC', w.name).split()) for w in words or ())


def read_reward(frame, task, hit):
    """只支持已观察到的三枚评分、20 行程和 20000 奖励。调用方另行确认预算和双帧。"""
    if frame is None or frame.shape[:2] != (1080, 1920):
        return None
    if (frame[390:724:6, 540:1290:6, :3].min(axis=2) > 208).mean() > .79:
        return None
    if not (hit('coffee_complete', 839, 151, 1080, 244, .90) and
            hit('coffee_stars', 960, 216, 1138, 300, .83)):
        return None
    claim = hit('coffee_claim', 1211, 945, 1396, 1040, .84)
    paid = hit('coffee_paid', 853, 520, 1067, 652, .85)
    if bool(claim) == bool(paid):
        return None
    words = _read(frame, task, 1735, 29, 1843, 91)
    found = len(words) == 1 and re.fullmatch(r'([0-9]{1,3})/300', words[0])
    if not found or int(found[1]) > 300:
        return None
    energy = int(found[1])
    if claim:
        if not (energy >= COST and 1270 <= claim[0] <= 1320 and 968 <= claim[1] <= 1010 and
                hit('coffee_skip', 520, 945, 752, 1040, .85) and
                hit('coffee_again', 853, 946, 1067, 1039, .84)):
            return None
        # 分行取字，避开右侧指针与 1/1 上方的宝箱花纹。
        if (''.join(_read(frame, task, 1190, 900, 1384, 953)) != '消耗:20'
                or _read(frame, task, 1228, 958, 1346, 1012) != ('领取奖励',)):
            return None
        if ''.join(_read(frame, task, 895, 574, 1026, 657)) != '1/1耗费空闲行程':
            return None
        if _read(frame, task, 895, 705, 1034, 768) != (str(AMOUNT),):
            return None
        return Reward('ready', energy, COST, claim, 0)
    # “跳过并退出”也会匹配“退出”，不能只看局部文字。确认两按钮和实际奖励数额。
    if not (hit('coffee_exit', 616, 945, 795, 1040, .85) and
            hit('coffee_again', 1110, 946, 1310, 1039, .84) and
            not hit('coffee_skip', 520, 945, 752, 1040, .85)):
        return None
    if (_read(frame, task, 864, 372, 1054, 450) != ('获得道具',)
            or _read(frame, task, 899, 534, 1026, 648) != (str(AMOUNT),)):
        return None
    return Reward('paid', energy, 0, None, AMOUNT)


def verified(before, after):
    """核对领取前后界面和行程差额。仅说明显示获得道具，不等于已核对库存。"""
    return bool(before and after and before.state == 'ready' and before.point
                and before.cost == COST and before.amount == 0 and after.state == 'paid'
                and after.point is None and after.cost == 0 and after.amount == AMOUNT
                and 0 <= after.energy < before.energy <= 300
                and before.energy - after.energy == before.cost)


def claim_once(task, native, lease, journal, read, guard, budget) -> int:
    """read 每次使用新的游戏帧。只返回已核验的消耗，结果不明时停机并保留记录。"""
    if not claim_allowed(task.config, budget, COST):
        return 0

    def check():
        lease.assert_valid()
        guard()

    def observe():
        check()
        value = read()
        check()
        return value

    journal.assert_clear()
    before = observe()
    if (not before or before.state != 'ready' or before.cost != COST
            or not COST <= before.energy <= 300 or before.amount != 0 or not before.point):
        return 0
    x, y = before.point
    if not (1270 <= x <= 1320 and 968 <= y <= 1010):
        return 0
    task.sleep(.12)
    if observe() != before or observe() != before:
        return 0
    if not claim_allowed(task.config, budget, COST):
        return 0
    plan = ActionPlan('coffee', 'coffee_reward', 'result', 'coffee_claim',
                      f'空闲行程 {before.energy} → {before.energy-COST}，获得道具 {AMOUNT}', mutating=True)
    token = journal.begin(plan)
    if not token:
        raise RuntimeError('咖啡工坊领奖记录缺失，未提交')
    try:
        def input_guard():
            check()
            if not claim_allowed(task.config, budget, COST):
                raise RuntimeError('咖啡领取次数或剩余行程无效')

        input_guard()
        native.click_client('coffee_claim', before.point, input_guard)
        previous = None
        for _ in range(26):
            task.sleep(.15)
            after = observe()
            if verified(before, after):
                if after == previous:
                    journal.confirm(token, plan.expected_effect)
                    return COST
                previous = after
            else:
                previous = None
        raise RuntimeError('未确认连续两帧一致的到账画面')
    except Exception as error:
        journal.mark_uncertain(token, '咖啡工坊领奖未核验：' + type(error).__name__)
        raise RuntimeError('咖啡工坊领奖结果不明，保留待核验记录，不重试') from error
