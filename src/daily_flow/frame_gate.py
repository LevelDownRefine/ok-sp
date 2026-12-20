"""基于 ok-script 的共享取帧检查与尺寸归一化。"""
from typing import Any


class FrameGate:
    """复用 OK TaskExecutor 的捕获时间，拒绝重复旧帧作为独立证据。

    OK 3.0.26 的 TaskExecutor.next_frame() 在 get_frame() 返回同一帧后赋值
    _last_frame_time = time.time()，因此相同或倒退时间一律视为旧帧。
    """

    def __init__(self):
        self._frame = None
        self._time = None
        # 一旦传过 viewport，此后每帧都比较有效布局；_legacy 记录上一次旧式调用的布局
        # （未给 client_size 时记为 'unknown'），供首次传 viewport 时比较。
        self._viewport = None
        self._legacy = None

    def accept(self, frame: Any, executor: Any = None, *, client_size=None,
               viewport=None, anchor='center') -> Any:
        """viewport 为 src.resolution.Viewport 时，按其有效画面归一化；未验证布局、
        尺寸突变或与 client_size 不一致都停止。

        同一 gate 一旦传过 viewport，后续旧式调用须给出 client_size，按整幅 16:9 布局
        比较，布局或尺寸变化、缺少尺寸都停止；首次传 viewport 前的旧式调用也参与比较。
        从未传过 viewport 的 gate 行为与原来相同。"""
        if frame is None:
            raise RuntimeError('未取得画面，停止输入。')
        if viewport is not None:
            reason = viewport.input_reason()
            if reason:
                raise RuntimeError(f'{reason}，停止输入。')
            if client_size is not None and tuple(client_size) != viewport.client:
                raise RuntimeError(f'绑定客户区 {client_size} 与有效画面 {viewport.client} 不一致，停止输入。')
            previous = self._viewport if self._viewport is not None else self._legacy
            if previous == 'unknown':
                raise RuntimeError('此前画面未给出客户区尺寸，无法核对布局，停止输入。')
            if previous is not None and viewport != previous:
                raise RuntimeError(f'画面布局由 {previous.area}@{previous.client} 变为 {viewport.area}@{viewport.client}，停止输入。')
            raw_size = tuple(getattr(frame, 'shape', ())[:2][::-1])
            if raw_size != viewport.client:
                raise RuntimeError(f'截图尺寸 {raw_size} 与有效画面的客户区 {viewport.client} 不一致，停止输入。')
        elif client_size is not None:
            from src.resolution import unsupported_reason
            raw_size = getattr(frame, 'shape', ())[:2][::-1]
            reason = unsupported_reason(client_size)
            if reason:
                raise RuntimeError(f'{reason}，停止输入。')
            if tuple(raw_size) != tuple(client_size):
                raise RuntimeError(f'截图尺寸 {tuple(raw_size)} 与绑定客户区 {client_size} 不一致，停止输入。')
        legacy = None
        if viewport is None:
            from src.resolution import Viewport
            legacy = 'unknown' if client_size is None else Viewport.full(tuple(client_size))
            if self._viewport is not None:
                if legacy == 'unknown':
                    raise RuntimeError('已按有效画面校验的任务缺少客户区尺寸，停止输入。')
                if legacy != self._viewport:
                    old = self._viewport
                    raise RuntimeError(f'画面布局由 {old.area}@{old.client} 变为 {legacy.area}@{legacy.client}，停止输入。')
        stamp = getattr(executor, '_last_frame_time', None)
        if stamp is not None:
            if not isinstance(stamp, (int, float)) or stamp <= 0:
                raise RuntimeError('画面缺少有效捕获时间，停止读取。')
            if self._time is not None and stamp <= self._time:
                raise RuntimeError('重复或过期画面，停止读取。')
            self._time = stamp
        elif frame is self._frame:
            raise RuntimeError('重复画面对象，停止读取。')
        self._frame = frame
        if legacy is not None:
            self._legacy = legacy
        if viewport is not None:
            self._viewport = viewport
            return viewport.normalize(frame, anchor)
        from src.resolution import normalize_frame
        return normalize_frame(frame)
