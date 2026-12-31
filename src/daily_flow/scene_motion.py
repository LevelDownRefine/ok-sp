"""按画面分块比较两帧的灰度变化，判断场景是否静止。"""
import cv2
import numpy as np


def scene_tiles(frame: np.ndarray) -> np.ndarray:
    """将 1920×1080 的 BGR 或 BGRA 画面中部缩小，返回 120 行灰度值，每行对应一格 10×10 像素。"""
    gray = cv2.cvtColor(frame[160:800, 480:1680, :3], cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (150, 80), interpolation=cv2.INTER_AREA).astype('float32')
    return gray.reshape(8, 10, 15, 10).transpose(0, 2, 1, 3).reshape(120, 100)


def is_still(before: np.ndarray | None, tiles: np.ndarray, *, threshold: float) -> bool:
    """比较两帧的分块灰度，至少 30 格有纹理且格内平均绝对差的中位数不超过阈值时判为静止。"""
    if before is None:
        return False
    rich = np.minimum(before.std(axis=1), tiles.std(axis=1)) >= 4
    return bool(rich.sum() >= 30 and np.median(abs(tiles - before).mean(axis=1)[rich]) <= threshold)
