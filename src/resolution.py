"""将受支持的客户区帧统一到模板尺寸，输入前再映射回客户区。"""

BASE = (1920, 1080)
MIN_SIZE = (1280, 720)
MAX_SIZE = (3840, 2160)
# 宽高比与 16:9 的相对偏差上限（含端点）为 1/ASPECT_TOLERANCE_DENOMINATOR，即 0.5%。
# 1366×768 约差 0.05%，1920×1079 约差 0.09%。用整数比较，避免浮点在端点误拒。
ASPECT_TOLERANCE_DENOMINATOR = 200


def unsupported_reason(size):
    """返回不支持的原因；支持时返回 None。不修改窗口或分辨率。"""
    if not (isinstance(size, (tuple, list)) and len(size) == 2
            and all(type(n) is int for n in size)):
        return '客户区尺寸无效'
    w, h = size
    if w <= 0 or h <= 0:
        return f'客户区 {w}×{h} 无效'
    # |w/h - 16/9| / (16/9) > 1/200  ⇔  200·|9w - 16h| > 16h
    if ASPECT_TOLERANCE_DENOMINATOR * abs(BASE[1] * w - BASE[0] * h) > BASE[0] * h:
        return f'客户区 {w}×{h} 不是 16:9，请调整为无黑边的 16:9 窗口'
    if w < MIN_SIZE[0] or h < MIN_SIZE[1]:
        return f'客户区 {w}×{h} 过小，至少需要 {MIN_SIZE[0]}×{MIN_SIZE[1]}'
    if w > MAX_SIZE[0] or h > MAX_SIZE[1]:
        return f'客户区 {w}×{h} 过大，最大支持 {MAX_SIZE[0]}×{MAX_SIZE[1]}'
    return None


def supported_size(size):
    return unsupported_reason(size) is None


def normalize_frame(frame):
    """只缩放识别用的帧，不修改 OK 的截图缓存和窗口信息。"""
    if not hasattr(frame, '__array_interface__'):
        return frame
    import numpy as np
    if not isinstance(frame, np.ndarray):
        return frame
    size = tuple(int(n) for n in frame.shape[:2][::-1])
    reason = unsupported_reason(size) if frame.ndim >= 2 else '截图尺寸无效'
    if reason:
        raise RuntimeError(f'不支持的截图尺寸：{reason}')
    if size == BASE:
        return frame
    import cv2
    interpolation = cv2.INTER_AREA if size[0] > BASE[0] else cv2.INTER_CUBIC
    return cv2.resize(frame, BASE, interpolation=interpolation)


def client_point(point, size):
    """沿用原有点击坐标的四舍五入规则，越界时禁止输入。"""
    reason = unsupported_reason(size)
    if reason:
        raise RuntimeError(f'不支持的游戏客户区：{reason}')
    if (not isinstance(point, (tuple, list)) or len(point) != 2
            or not all(type(n) is int for n in point)
            or not (0 <= point[0] < BASE[0] and 0 <= point[1] < BASE[1])):
        raise RuntimeError('目标超出识别区域或坐标无效')
    x, y = point
    w, h = size
    return round(x * w / BASE[0]), round(y * h / BASE[1])
