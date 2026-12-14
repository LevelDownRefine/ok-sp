from ok import BaseTask, og
from ok.ui.qt.kit import icon
from src.read_daily import analyze


class DailyReadTask(BaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = icon('scan')
        self.name = '日常页面检查（只读）'
        self.description = '请手动打开城中漫游、历练或城市地产。仅检查当前画面，二测规则待验证。'
        self.default_config.update({'最低置信度（%）': 70, '同时预览截图': True})
        self.config_type['最低置信度（%）'] = {'min': 1, 'max': 100}

    def run(self):
        frame = self.next_frame()
        if frame is None or not frame.size:
            self.log_error('没有收到画面，请检查绑定和窗口状态。')
            return
        threshold = self.config['最低置信度（%）'] / 100
        result, _, _ = analyze(frame, self.executor.feature_set,
                               lambda image: self.ocr(frame=image, threshold=threshold))
        self.info_set('识别页面', result.page)
        self.info_set('识别依据', result.source or '不足')
        og.my_app.ready.emit(frame.copy() if self.config['同时预览截图'] else None, result)
