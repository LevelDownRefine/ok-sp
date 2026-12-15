"""公测活动、邮件与结算的保守识别。只显示状态，不输出信件正文。"""
from src.daily import UNKNOWN, Item, Observation
from src.mail import MAIL, MAIL_FEATURES, inspect_mail
from src.signin import SIGNS, inspect_signin

SETTLE = '历练结算'
EXTRA = {'sp_sign_today': '签到 · 当天格', 'sp_mail_asset': '邮件 · 附件区',
         'sp_reward_ready': '活动或邮件 · 待领', 'sp_reward_done': '活动或邮件 · 已领',
         'sp_result': '历练 · 结算页标题', 'sp_result_reward': '历练 · 结算奖励区',
         **MAIL_FEATURES}


def inspect_extra(words, marks, *, allow_signin=True, mail_layout=True):
    sign = inspect_signin(words, marks) if allow_signin else Observation()
    mail = inspect_mail(words, marks, verified_layout=mail_layout)
    result = any(m.text == 'sp_result' for m in marks)
    if (sign.page != UNKNOWN) + (mail.page != UNKNOWN) + result != 1:
        return Observation()
    if result:
        if not any(m.text == 'sp_result_reward' for m in marks):
            return Observation()
        return Observation(SETTLE, (Item('结算奖励', '可见', '未确认实际扣除或到账'),), '双模板')
    return sign if sign.page != UNKNOWN else mail
