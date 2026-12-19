"""对可恢复的窗口遮挡做有限复核，不切换焦点或重发未知操作。"""
class WindowTemporarilyBlocked(RuntimeError):
    """同一个已绑定窗口暂时被遮挡或不在前台。"""


class RetryExhausted(RuntimeError):
    pass


class WindowRetry:
    def __init__(self, task):
        self.task = task
        self.count = 0

    def clear(self):
        self.count = 0

    def pause(self, error):
        if self.count >= 3:
            raise RetryExhausted(f'窗口遮挡或失焦仍未恢复，已复核 3 次：{error}') from error
        self.count += 1
        self.task.info_set('窗口遮挡复核', f'{self.count}/3，2 秒后重新识别：{error}')
        self.task.sleep(2.)

    def read(self, capture):
        while True:
            try:
                return capture()
            except WindowTemporarilyBlocked as blocked:
                self.pause(blocked)

def check_readable(native):
    """No waiting here: callers may still own held keys and must release first."""
    probe = getattr(type(native), 'check_readable', None)
    if probe is None:
        native.check()
    else:
        probe(native)

def read_guarded(retry, check, read):
    """Read only, including post-submit receipts. No input in the retry body."""
    def capture():
        check()
        value = read()
        check()
        return value

    retry.clear()
    return retry.read(capture)


def target_uncovered(native, point):
    probe = getattr(type(native), 'preflight_click', None)
    if probe is not None:
        probe(native, point)
