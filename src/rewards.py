"""公测活动、邮件与结算的保守识别。只显示状态，不输出信件正文。"""
import re

from src.daily import DONE, READY, UNKNOWN, Item, Observation

SIGNS = ('开幕签到', '十四日推演')
MAIL = '邮件'
SETTLE = '历练结算'
# 待公测截图校验。标志由使用者在获准截图中圈选，不假定固定日格坐标。
EXTRA = {'sp_sign_today': '签到 · 当天格', 'sp_mail_asset': '邮件 · 附件区',
         'sp_reward_ready': '活动或邮件 · 待领', 'sp_reward_done': '活动或邮件 · 已领',
         'sp_result': '历练 · 结算页标题', 'sp_result_reward': '历练 · 结算奖励区'}


def _near(a, b):
    return abs(a.x-b.x) < .11 and abs(a.y-b.y) < .14


def inspect_extra(words, marks):
    texts = {w.text for w in words}
    signs = texts.intersection(SIGNS)
    mailbox = any(w.text in {'邮件', '信箱', '邮箱'} and w.y < .3 for w in words)
    result = any(m.text == 'sp_result' for m in marks)
    if len(signs) + mailbox + result != 1:
        return Observation()
    if result:
        if not any(m.text == 'sp_result_reward' for m in marks):
            return Observation()
        return Observation(SETTLE, (Item('结算奖励', '可见', '未确认实际扣除或到账'),), '双模板')
    if signs:
        page = signs.pop()
        days = [w for w in words if re.fullmatch(r'第\d{1,2}天', w.text)]
        anchors = [m for m in marks if m.text == 'sp_sign_today']
        if not anchors and len(days) < 2:
            return Observation()
        name = '今日签到'
        nearby = [w.text for w in days if len(anchors) == 1 and _near(w, anchors[0])]
        value = nearby[0] if len(nearby) == 1 else '日期未确认'
    else:
        page = MAIL
        anchors = [m for m in marks if m.text == 'sp_mail_asset']
        if not anchors and not texts.intersection({'附件', '邮件附件', '重要信件', '一键领取', '全部领取'}):
            return Observation()
        name, value = '邮件附件', '仅当前附件区'
    state, reason = UNKNOWN, '缺少唯一标志'
    if len(anchors) == 1:
        near = [m.text for m in marks if _near(m, anchors[0]) and m.text in ('sp_reward_ready', 'sp_reward_done')]
        if len(near) == 1:
            state = READY if near[0] == 'sp_reward_ready' else DONE
            reason = '同区状态模板'
    return Observation(page, (Item(name, value, reason, state, page),), '模板 + OCR' if anchors else 'OCR')
