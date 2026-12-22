"""通过 ok-script 读取局部文字；保留既有裁图及规范化规则。"""
from unicodedata import normalize


def read_region_boxes(frame, task, x, y, r, b, *, threshold):
    """按当前帧的像素区域识别，OK 返回整帧坐标。"""
    h, w = frame.shape[:2]
    return task.ocr(frame=frame[:, :, :3], x=x/w, y=y/h, to_x=r/w, to_y=b/h,
                    threshold=threshold, log=False, screenshot=False)


def read_region_words(frame, task, x, y, r, b):
    import cv2
    crop = cv2.resize(frame[y:b, x:r, :3], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    words = task.ocr(frame=crop, threshold=.75, log=False, screenshot=False)
    return tuple(''.join(normalize('NFKC', w.name).split()) for w in words or ())
