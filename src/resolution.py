"""将受支持的客户区帧统一到模板尺寸，输入前再映射回客户区。"""

BASE = (1920, 1080)
SUPPORTED = ((1280, 720), (1600, 900), BASE, (2560, 1440), (3840, 2160))


def supported_size(size):
    return (isinstance(size, (tuple, list)) and len(size) == 2
            and all(type(n) is int for n in size) and tuple(size) in SUPPORTED)


def normalize_frame(frame):
    """只缩放识别用的帧，不修改 OK 的截图缓存和窗口信息。"""
    if not hasattr(frame, '__array_interface__'):
        return frame
    import numpy as np
    if not isinstance(frame, np.ndarray):
        return frame
    size = frame.shape[:2][::-1]
    if not supported_size(size):
        raise RuntimeError(f'不支持的截图尺寸 {size}，请检查游戏客户区分辨率')
    if size == BASE:
        return frame
    import cv2
    interpolation = cv2.INTER_AREA if size[0] > BASE[0] else cv2.INTER_CUBIC
    return cv2.resize(frame, BASE, interpolation=interpolation)


def client_point(point, size):
    """沿用原有点击坐标的四舍五入规则，越界时禁止输入。"""
    if not supported_size(size):
        raise RuntimeError(f'不支持的游戏客户区尺寸 {size}')
    if (not isinstance(point, (tuple, list)) or len(point) != 2
            or not all(type(n) is int for n in point)
            or not (0 <= point[0] < BASE[0] and 0 <= point[1] < BASE[1])):
        raise RuntimeError('目标超出识别区域或坐标无效')
    x, y = point
    w, h = size
    return round(x * w / BASE[0]), round(y * h / BASE[1])
