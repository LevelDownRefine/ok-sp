"""清理识别结果中的空白文字块。"""
from collections.abc import Iterable

# 简中 PC 身份区（识别坐标 1920×1080，右、下不含）：左下 UID、菜单的头像和昵称、
# 左上账号栏及右上登录信息。
IDENTITY_BOXES = ((0, 995, 530, 1080), (0, 0, 824, 336), (1430, 0, 1920, 117))


def _place(box, x, y, w, h):
    """识别坐标区域放进有效画面 (x, y, w, h) 后完整覆盖它的客户区整数区域。"""
    l, t, r, b = box
    return x + l*w//1920, y + t*h//1080, x + (r*w + 1919)//1920, y + (b*h + 1079)//1080


def _identity_client_boxes(frame):
    """身份区在这一帧客户区中可能占据的范围 (l, t, r, b) 列表。

    16:9 客户区且确认无黑边时与原来按整帧比例的结果逐像素相同。否则（有黑边、无法
    确认或非 16:9 客户区）不只用单帧候选区域，而是遮住下面两类位置的外包：
    1. 所有与这一帧相容的居中有效画面：每侧黑边宽度不超过两侧贴边暗带的较大者加
       BAR_SYMMETRY_PX（两侧都没有暗线时为 0；一侧黑边里有字幕或控件时，另一侧
       仍限定宽度），有效画面从去掉这些黑边到整个客户区（含按整帧比例拉伸）。
       各坐标随黑边宽度线性变化，取两端即得外包；
    2. 按较短边等比缩放的 16:9 画面停靠在客户区任意位置（居中留边或贴角的宽屏、
       高屏布局，#46、#47 尚未确认）。16:9 客户区时就是整帧，与第 1 类相同。
    整帧全黑或暗带占满时外包就是整帧，即全部遮住，不保存或显示无法确认的原图。
    """
    from src.resolution import BAR_SYMMETRY_PX, _aspect_16_9, _edge_run, detect_content_area
    height, width = frame.shape[:2]
    area, _ = detect_content_area(frame)
    if area == (0, 0, width, height) and _aspect_16_9(width, height):
        return [_place(box, 0, 0, width, height) for box in IDENTITY_BOXES]
    import numpy as np
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8:
        return [(0, 0, width, height)]  # 无法判断暗带，整帧遮住
    rgb = frame if frame.ndim == 2 else frame[..., :3]

    def bound(axis, size):
        # 两侧都没有暗线时这一方向不可能有居中黑边。
        run = max(_edge_run(rgb, axis, False), _edge_run(rgb, axis, True))
        return min(size, run + BAR_SYMMETRY_PX) if run else 0
    bx, by = bound(1, width), bound(0, height)
    if _aspect_16_9(width, height):
        fw, fh = width, height
    else:
        scale = min(width/1920, height/1080)
        fw, fh = min(width, round(1920*scale)), min(height, round(1080*scale))
    out = []
    for box in IDENTITY_BOXES:
        l, t, r, b = box
        # 左缘最小值：左侧无黑边、右侧黑边最宽；右缘最大值：左侧黑边最宽、右侧无黑边。
        out.append((l*(width - bx)//1920, t*(height - by)//1080,
                    min(width, (bx*(1920 - r) + r*width + 1919)//1920),
                    min(height, (by*(1080 - b) + b*height + 1079)//1080)))
        # 16:9 画面贴左上时取最小值，贴右下时取最大值。
        out.append((l*fw//1920, t*fh//1080,
                    width - fw + (r*fw + 1919)//1920, height - fh + (b*fh + 1079)//1080))
    return out


def private_screenshot(frame):
    """屏蔽简中 PC 画面的身份区，仅处理保存和预览副本，不改写传入的帧。

    ok-script 保存和预览时只传入单帧，没有多帧稳定的区域可用，因此逐帧按所有可能的
    有效画面遮挡（见 _identity_client_boxes），布局突变时下一帧也不依赖旧结果。
    """
    if frame is None:
        return None
    masked = frame.copy()
    for l, t, r, b in _identity_client_boxes(frame):
        block = masked[t:b, l:r]
        block[...] = 0
        if masked.ndim == 3 and masked.shape[2] == 4:
            block[:, :, 3] = 255
    return masked


def recognized_text(boxes: Iterable[object] | None) -> list[str]:
    result = []
    for box in boxes or ():
        value = getattr(box, 'name', None)
        if isinstance(value, str) and value.strip():
            result.append(value.strip())
    return result
