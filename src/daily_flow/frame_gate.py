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
        self._viewport = None

    def accept(self, frame: Any, executor: Any = None, *, client_size=None,
               viewport=None, anchor='center') -> Any:
        """viewport 为 src.resolution.Viewport 时，按其有效画面归一化；未验证布局、
        尺寸突变或与 client_size 不一致都停止。未传 viewport 时行为与原来相同。"""
        if frame is None:
            raise RuntimeError('未取得画面，停止输入。')
        if viewport is not None:
            reason = viewport.input_reason()
            if reason:
                raise RuntimeError(f'{reason}，停止输入。')
            if client_size is not None and tuple(client_size) != viewport.client:
                raise RuntimeError(f'绑定客户区 {client_size} 与有效画面 {viewport.client} 不一致，停止输入。')
            if self._viewport is not None and viewport != self._viewport:
                raise RuntimeError(f'画面布局由 {self._viewport.area}@{self._viewport.client} 变为 {viewport.area}@{viewport.client}，停止输入。')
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
        if viewport is not None:
            self._viewport = viewport
            return viewport.normalize(frame, anchor)
        from src.resolution import normalize_frame
        return normalize_frame(frame)
