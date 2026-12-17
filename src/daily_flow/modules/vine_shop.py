"""红藤桌边服务。只用已核验的本局秘密线索逐笔购买，不刷新。"""
from dataclasses import dataclass, replace
import re
from unicodedata import normalize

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
    price: int = 3
    category: str = 'upgrade'
    name: str = ''
    owned: int | None = None
    effect: str = ''


def _extra_offers(frame, task, hit, clues, *, include_full=False):
    from src.daily_flow.modules.vine_shop_goods import read_offers
    return read_offers(frame, task, hit, clues, include_full=include_full)


def _owned_count(frame, task, category):
    from src.daily_flow.modules.vine_shop_goods import owned_count
    return owned_count(frame, task, category)


def _full_notice(frame, task, category):
    from src.daily_flow.modules.vine_shop_goods import full_notice
    return full_notice(frame, task, category)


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


def _all_offers(frame, task, hit, *, include_full=False):
    if frame is None or frame.shape[:2] != (1080, 1920) or not _shop(hit):
        return ()
    clues = _clues(frame, task)
    if clues is None or clues <= 0:
        return ()
    offers = []
    for key, name, kind, base, multiplier in UPGRADES:
        if clues < COST:
            break
        for x, y in ((0, 0), (540, 0), (0, 222), (540, 222)):
            if not hit('vine_shop_'+key, 582+x, 270+y, 941+x, 370+y):
                continue
            price = hit('vine_shop_cost3', 786+x, 450+y, 855+x, 500+y)
            buy = hit('vine_shop_buy', 851+x, 450+y, 938+x, 500+y)
            if not (price and buy and abs(buy[0]-894-x) <= 5 and abs(buy[1]-475-y) <= 5
                    and abs(price[1]-buy[1]) <= 3 and 66 <= buy[0]-price[0] <= 76):
                continue
            if _read(frame, task, 821+x, 460+y, 937+x, 496+y) != ('3', '购买'):
                continue
            label = _read(frame, task, 589+x, 285+y, 945+x, 376+y)
            if label != (name, f'提升{kind}等级,+{base}传闻+{multiplier}可信度'):
                continue
            offers.append(Offer(kind, (base, multiplier), clues, (x, y), buy))
    for offer in _extra_offers(frame, task, hit, clues, include_full=include_full):
        if (isinstance(offer, Offer) and type(offer.price) is int
                and 1 <= offer.price <= min(9, clues) and offer.clues == clues
                and offer.category in ('upgrade', 'white', 'red')
                and all(offer.slot != old.slot for old in offers)):
            offers.append(offer)
    return tuple(offers)


def _offer(frame, task, hit, blocked=()):
    return next((offer for offer in _all_offers(frame, task, hit)
                 if (offer.kind, offer.slot) not in blocked), None)


def _banner(frame, task, offer):
    words = _read(frame, task, 785, 236, 1148, 338)
    if len(words) != 3:
        return None
    level = re.fullmatch(offer.kind+r'([1-9][0-9]?)级', words[0])
    if level and all(re.fullmatch('[0-9]{1,4}', w) for w in words[1:]):
        return int(level[1]), int(words[1]), int(words[2])


def _refusal_texts(frame, task):
    """识别明确拒购语义，不能把余额不变、普通提示或询问当作拒购回执。

    不依赖未知弹窗坐标；只在本次购买后读取。通用文案仍需真实买满画面验证。
    """
    ocr = getattr(task, 'ocr', None)
    if not callable(ocr):
        return set()
    words = ocr(frame=frame, threshold=.80, log=False, screenshot=False)
    result = set()
    for word in words or ():
        name = getattr(word, 'name', None)
        if not isinstance(name, str):
            continue
        text = ''.join(normalize('NFKC', name).split())
        if any(w in text for w in ('是否', '确认', '?', '未达', '尚未')):
            continue
        if re.search(r'(?:无法购买|不能购买|不可购买|已售罄|'
                     r'(?:购买次数|升级次数|等级)(?:已)?(?:达到|达|至)(?:最大|最高)?上限|'
                     r'(?:已达到|已达)(?:最大|最高)等级|等级已满)', text):
            result.add(text)
    return result


def _refusal(frame, task, baseline=()):
    return next(iter(sorted(_refusal_texts(frame, task).difference(baseline))), '')


def _buy_one(task, native, lease, journal, read, guard, offer, refusal_baseline,
             full_baseline=False):
    """每笔独立记账，返回是否升级及已核验分值；明确拒购返回 False。"""
    def check():
        lease.assert_valid()
        guard()

    def sample():
        check()
        frame, hit = read()
        check()
        return frame, hit

    def refusal(frame):
        if offer.category == 'upgrade':
            return _refusal(frame, task, refusal_baseline)
        return ('库存已满' if not full_baseline and
                _full_notice(frame, task, offer.category) else '')

    check()
    expected = offer.clues-offer.price
    plan = ActionPlan('vine', 'shop_upgrade', 'shop', 'vine_upgrade',
                      f'{offer.name or offer.kind}，秘密线索 {offer.clues} → {expected}', mutating=True)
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
        refused = ''
        rejected_settled = False
        debit_seen = False
        for _ in range(60):
            task.sleep(.06)
            frame, hit = sample()
            if frame is None or frame.shape[:2] != (1080, 1920):
                raise RuntimeError('升级期间窗口画面无效')
            clues = _clues(frame, task)
            debit_seen = debit_seen or (clues is not None and clues != offer.clues)
            notice = hit('vine_notice', 870, 355, 1050, 469, threshold=.86)
            if notice:
                refused = refused or refusal(frame)
                if not refused:
                    raise RuntimeError('出现额外确认提示')
                rejected_settled = False
                # 只等提示自行消失。未观察过的弹窗不猜确认或关闭坐标。
                continue
            if not _shop(hit):
                settled = False
                rejected_settled = False
                value = _banner(frame, task, offer) if offer.category == 'upgrade' else None
                if value is None:
                    continue
                if old is None:
                    old = value
                # 不能把已有的二级数值当成本次升级结果，必须亲眼读到等级和两个增量。
                if value == (old[0]+1, old[1]+offer.delta[0], old[2]+offer.delta[1]):
                    confirmed = value[1:]
                continue
            current_refusal = refusal(frame) if old is None else ''
            refused = refused or current_refusal
            if refused and old is None and not debit_seen:
                # 拒购提示后回到同一商品且余额未动，连续两帧核对后才结束记录。
                same_product = any(replace(candidate, owned=offer.owned) == offer
                                   for candidate in _all_offers(frame, task, hit, include_full=True))
                rejected = not current_refusal and same_product
                if rejected and rejected_settled:
                    check()
                    journal.confirm(token, f'购买被拒绝：{refused}；秘密线索仍为 {offer.clues}，商品未变')
                    info = getattr(task, 'info_set', None)
                    if callable(info):
                        info('本局升级', f'{offer.kind} 已达上限或不可购买，继续其他商品')
                    return False, {}
                rejected_settled = rejected
                continue
            x, y = offer.slot
            empty = hit('vine_shop_empty', 592+x, 300+y, 808+x, 491+y)
            same_offer = replace(offer, clues=expected)
            available = empty or same_offer in _all_offers(frame, task, hit)
            if offer.category in ('white', 'red'):
                owned = _owned_count(frame, task, offer.category)
                confirmed = (owned if type(offer.owned) is int and type(owned) is int
                             and owned == offer.owned + 1 else None)
                available = empty
            if not confirmed or not available or clues != expected:
                settled = False
                continue
            if settled:
                check()
                journal.confirm(token, f'{plan.expected_effect}，核验结果 {confirmed}')
                if offer.effect == 'hand_limit':
                    task.vine_hand_count = 9
                return True, {offer.kind: confirmed} if offer.category == 'upgrade' else {}
            settled = True
        raise RuntimeError('缺少牌型升级、空槽或秘密线索差额回执')
    except Exception as error:
        journal.mark_uncertain(token, '红藤升级待核验：'+type(error).__name__)
        raise RuntimeError('红藤升级结果不明，已停止并保留记录，不重试') from error


def handle_shop(task, native, lease, journal, read, guard):
    """用本次入店线索连续购买，逐笔确认后累积分值，满级商品本店不再提交。"""
    updated = {}
    blocked = set()
    limit = None
    expected_balance = None

    def sample():
        lease.assert_valid()
        guard()
        frame, hit = read()
        lease.assert_valid()
        guard()
        return frame, hit

    attempts = 0
    purchases = 0
    while task.config.get(OPTION) is True:
        journal.assert_clear()
        frame, hit = sample()
        offer = _offer(frame, task, hit, blocked)
        if not offer or (limit is not None and attempts >= limit):
            return updated
        if expected_balance is not None and offer.clues != expected_balance:
            # 上笔已确认，新的余额不明时不再购买，由活动层继续下一回合。
            return updated
        if limit is None:
            limit = offer.clues + 4
        refusal_baseline = _refusal_texts(frame, task)
        full_baseline = (offer.category != 'upgrade'
                         and _full_notice(frame, task, offer.category))
        if full_baseline:
            blocked.add((offer.kind, offer.slot))
            continue
        frame, hit = sample()
        if (_offer(frame, task, hit, blocked) != offer
                or task.config.get(OPTION) is not True):
            return updated
        refusal_baseline.update(_refusal_texts(frame, task))
        if offer.category != 'upgrade':
            full_baseline = full_baseline or _full_notice(frame, task, offer.category)
            if full_baseline:
                blocked.add((offer.kind, offer.slot))
                continue
        bought, values = _buy_one(task, native, lease, journal, read, guard,
                                  offer, refusal_baseline, full_baseline)
        attempts += 1
        if bought:
            updated.update(values)
            expected_balance = offer.clues - offer.price
            purchases += 1
            info = getattr(task, 'info_set', None)
            if callable(info):
                info('本次购物', f'已核验 {purchases} 件，剩余 {expected_balance} 枚本局线索')
        else:
            blocked.add((offer.kind, offer.slot))
            expected_balance = offer.clues
    return updated
