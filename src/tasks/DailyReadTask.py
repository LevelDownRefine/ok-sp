from ok import BaseTask, og
from ok.ui.qt.kit import icon
from src.daily import TITLES, observe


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
        # OK 按画面尺寸加载本地裁图。模板与 OCR 共用一帧，避免翻页时混用证据。
        hits = set()
        features = self.executor.feature_set
        if features and features.check_size(frame):
            for key, page in TITLES.items():
                if self.feature_exists(key):
                    box = self.find_one(key, frame=frame, threshold=.92)
                    if box and box.x < frame.shape[1] * .24 and box.y < frame.shape[0] * .14:
                        hits.add(page)
        boxes = self.ocr(frame=frame, threshold=self.config['最低置信度（%）'] / 100)
        result = observe(boxes, frame.shape[1], frame.shape[0], hits)
        self.info_set('识别页面', result.page)
        self.info_set('识别依据', result.source or '不足')
        og.my_app.ready.emit(frame.copy() if self.config['同时预览截图'] else None, result.report())
