"""诊断画面遮挡与 OCR 文本清理。"""
from collections.abc import Iterable


def blur_diagnostic_frame(frame, og):
    """使用框架的遮挡区域和算法，原帧返回时由调用方决定是否继续。"""
    from ok.util.blur import apply_blur_areas, get_blur_algorithm
    return apply_blur_areas(frame, og.config.get('blur_area'),
                            get_blur_algorithm(getattr(og, 'global_config', None)))


def recognized_text(boxes: Iterable[object] | None) -> list[str]:
    result = []
    for box in boxes or ():
        value = getattr(box, 'name', None)
        if isinstance(value, str) and value.strip():
            result.append(value.strip())
    return result
