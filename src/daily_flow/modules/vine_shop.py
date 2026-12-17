"""红藤桌边服务。每次进店最多一件，只使用 3 枚本局秘密线索升级牌型。"""
from dataclasses import dataclass
import re

from src.daily_flow.contracts import ActionPlan
from src.daily_flow.modules.coffee_reward import _read

OPTION = '使用秘密线索升级牌型'
COST = 3
# 只接受录像中能核对升级前后等级及分值的品种。
UPGRADES = (
    ('flush', '同心拉格', '同族', 15, 3),
    ('four', '四彩拉格', '四家族', 40, 4),
    ('straight_flush', '完美拉格', '族中秘闻', 40, 5),
)
NEEDS = tuple('vine_shop_'+key for key in (
    'ledger', 'cost3', 'buy', 'empty', *(row[0] for row in UPGRADES)))


@dataclass(frozen=True)
class Offer:
    kind: str
    delta: tuple[int, int]
    clues: int
    slot: tuple[int, int]
    point: tuple[int, int]


def _shop(hit):
    return (hit('vine_shop', 342, 192, 677, 298)
            and hit('vine_refresh', 612, 902, 866, 1020)
            and hit('vine_next', 1060, 901, 1335, 1037, threshold=.84)
            and hit('vine_shop_ledger', 279, 15, 355, 104)
            and not hit('vine_notice', 870, 355, 1050, 469, threshold=.86))


def _clues(frame, task):
    words = _read(frame, task, 331, 39, 410, 94)
    if len(words) == 1 and re.fullmatch('[0-9]{1,3}', words[0]):
        return int(words[0])


def _offer(frame, task, hit):
    if frame is None or frame.shape[:2] != (1080, 1920) or not _shop(hit):
        return None
    for key, name, kind, base, multiplier in UPGRADES:
        for x, y in ((0, 0), (540, 0), (0, 222), (540, 222)):
            if not hit('vine_shop_'+key, 582+x, 270+y, 941+x, 370+y):
                continue
            price = hit('vine_shop_cost3', 786+x, 450+y, 855+x, 500+y)
            buy = hit('vine_shop_buy', 851+x, 450+y, 938+x, 500+y)
            if not (price and buy and abs(buy[0]-894-x) <= 5 and abs(buy[1]-475-y) <= 5
                    and abs(price[1]-buy[1]) <= 3 and 66 <= buy[0]-price[0] <= 76):
                return None
            if _read(frame, task, 821+x, 460+y, 937+x, 496+y) != ('3', '购买'):
                return None
            label = _read(frame, task, 589+x, 285+y, 945+x, 376+y)
            if label != (name, f'提升{kind}等级,+{base}传闻+{multiplier}可信度'):
                return None
            clues = _clues(frame, task)
            if clues is not None and clues >= COST:
                return Offer(kind, (base, multiplier), clues, (x, y), buy)
            return None
    return None


def _banner(frame, task, offer):
    words = _read(frame, task, 785, 236, 1148, 338)
    if len(words) != 3:
        return None
    level = re.fullmatch(offer.kind+r'([1-9][0-9]?)级', words[0])
    if level and all(re.fullmatch('[0-9]{1,4}', w) for w in words[1:]):
        return int(level[1]), int(words[1]), int(words[2])


def handle_shop(task, native, lease, journal, read, guard):
    """返回已核验的本局牌型分值。调用方重新识别下一回合按钮，不在同一店二次调用。"""
    def check():
        lease.assert_valid()
        guard()

    def sample():
        check()
        frame, hit = read()
        check()
        return frame, hit

    if task.config.get(OPTION) is not True:
        return {}
    journal.assert_clear()
    frame, hit = sample()
    offer = _offer(frame, task, hit)
    if not offer:
        return {}
    frame, hit = sample()
    if _offer(frame, task, hit) != offer or task.config.get(OPTION) is not True:
        return {}
    check()
    expected = offer.clues-COST
    plan = ActionPlan('vine', 'shop_upgrade', 'shop', 'vine_upgrade',
                      f'{offer.kind}升级，秘密线索 {offer.clues} → {expected}', mutating=True)
    token = journal.begin(plan)
    if not token:
        raise RuntimeError('红藤升级记录缺失，未提交')

    def input_guard():
        check()
        if task.config.get(OPTION) is not True:
            raise RuntimeError('已关闭秘密线索升级')

    try:
        input_guard()
        native.click_client('vine_upgrade', offer.point, input_guard)
        old = None
        confirmed = None
        settled = False
        for _ in range(60):
            task.sleep(.06)
            frame, hit = sample()
            if frame is None or frame.shape[:2] != (1080, 1920):
                raise RuntimeError('升级期间窗口画面无效')
            if hit('vine_notice', 870, 355, 1050, 469, threshold=.86):
                raise RuntimeError('出现额外确认提示')
            if not _shop(hit):
                settled = False
                value = _banner(frame, task, offer)
                if value is None:
                    continue
                if old is None:
                    old = value
                # 不能把已有的二级数值当成本次升级结果，必须亲眼读到等级和两个增量。
                if value == (old[0]+1, old[1]+offer.delta[0], old[2]+offer.delta[1]):
                    confirmed = value[1:]
                continue
            x, y = offer.slot
            empty = hit('vine_shop_empty', 592+x, 300+y, 808+x, 491+y)
            if not confirmed or not empty or _clues(frame, task) != expected:
                settled = False
                continue
            if settled:
                check()
                journal.confirm(token, f'{plan.expected_effect}，牌型分值 {confirmed}')
                return {offer.kind: confirmed}
            settled = True
        raise RuntimeError('缺少牌型升级、空槽或秘密线索差额回执')
    except Exception as error:
        journal.mark_uncertain(token, '红藤升级待核验：'+type(error).__name__)
        raise RuntimeError('红藤升级结果不明，已停止并保留记录，不重试') from error
