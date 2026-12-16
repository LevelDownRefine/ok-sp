"""在线窗口和离线检查共用的只读 Qt 总览。"""
from html import escape

from PySide6.QtWidgets import QTextEdit

from src.rounds import ROUND
from src.daily import DONE, READY, STATES, TODO, UNKNOWN


class Overview(QTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setStyleSheet('QTextEdit {background:#ffffff;color:#203041;border:1px solid #d9e0e6;padding:5px;}')

    def show_observation(self, result):
        if result.page == UNKNOWN:
            self.setPlainText(result.report())
            return
        if result.page == '一键日常':
            labels = {'completed': '已核验', 'skipped_no_work': '无可领奖励',
                      'skipped_cooldown': '冷却中', 'partial': '部分完成', 'unconfirmed': '未确认',
                      'not_implemented': '缺少适配', 'not_authorized': '未启用', 'pending': '未执行',
                      'uncertain': '待核账', 'not_returned': '未返回', 'failed': '已停止'}
            lines = ['<h3>一键日常</h3>', escape(result.note), '<hr>']
            for row in result.items:
                state = labels.get(row.value, row.value)
                color = '#147052' if row.value == 'completed' else '#7a4323'
                lines.append(f'<p><b>{escape(row.name)}</b>　'
                             f'<span style="color:{color}">{escape(state)}</span>'
                             f'<br>{escape(row.evidence)}</p>')
            self.setHtml(''.join(lines))
            return
        colors = {READY: '#a14e00', TODO: '#1758a0', DONE: '#147052', UNKNOWN: '#576673'}
        if result.source == '地产专查':
            colors.update({'读数': '#1758a0', '预览': '#576673'})
        summary = '&nbsp; &nbsp; '.join(
            f'<b style="color:{colors[s]}">{s} {sum(row.state == s for row in result.items)}</b>'
            for s in STATES)
        lines = [f'<b>{escape(result.page)}</b> · {escape(result.source)} &nbsp; &nbsp; {summary}']
        if result.note:
            lines.append('<br>' + escape(result.note))
        lines.append('<table cellspacing="0" cellpadding="3" width="100%">'
                     '<tr bgcolor="#e7eef6"><td width="14%">状态</td><td width="40%">项目</td>'
                     '<td width="23%">进度或数值</td><td>识别依据</td></tr>')
        for i, row in enumerate(result.items):
            bg = '#f4f7fa' if i % 2 else '#ffffff'
            lines.append(f'<tr bgcolor="{bg}"><td><b style="color:{colors[row.state]}">{row.state}</b></td>'
                         f'<td>{escape(row.name)}</td><td>{escape(row.value)}</td>'
                         f'<td>{escape(row.evidence)}</td></tr>')
        scope = '仅汇总本轮各页最后稳定画面。' if result.page == ROUND else '仅统计本帧列出的项目。'
        footer = scope + '已领取只表示界面标记。'
        if result.source == '地产专查':
            footer = '左右两栏用 / 分隔，? 表示缺少读数。已领取仅表示画面核验通过。'
        lines.append('</table><small>' + footer + '</small>')
        self.setHtml(''.join(lines))
