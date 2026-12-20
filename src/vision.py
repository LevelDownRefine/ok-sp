"""清理识别结果中的空白文字块。"""
from collections.abc import Iterable

# 简中 PC 身份区（识别坐标 1920×1080，右、下不含）：左下 UID、菜单的头像和昵称、
# 左上账号栏及右上登录信息。
IDENTITY_BOXES = ((0, 995, 530, 1080), (0, 0, 824, 336), (1430, 0, 1920, 117))


def _place(box, x, y, w, h):
    """识别坐标区域放进有效画面 (x, y, w, h) 后完整覆盖它的客户区整数区域。"""
    l, t, r, b = box
    return x + l*w//1920, y + t*h//1080, x + (r*w + 1919)//1920, y + (b*h + 1079)//1080


# 隐私路径的暗带测量（只用于遮挡，不影响 resolution.detect_content_area 和输入侧的黑边判定）。
# 一行/一列中亮于 BAR_LEVEL 的像素不超过 PRIVACY_LINE_BRIGHT 即视为“像黑边”，容纳黑边里的
# 零星亮点、短亮段和稀疏文字；从边缘向内连续不像黑边的线不超过 PRIVACY_GAP_PX 时继续向内找，
# 容纳贴边的细亮边框和黑边里的字幕块。两个阈值只会让暗带量得偏宽，即多遮、不会漏遮。
PRIVACY_LINE_BRIGHT = 0.30
PRIVACY_GAP_PX = 48


def _dark_band(rgb, axis, from_end):
    """从一侧边缘量起的暗带宽度：最后一条像黑边的线到边缘的距离，中间的间断都不超过
    PRIVACY_GAP_PX。返回 0 表示边缘附近 PRIVACY_GAP_PX 条线内没有像黑边的线。"""
    import numpy as np
    from src.resolution import BAR_LEVEL
    n, i, step, last = rgb.shape[axis], 0, 64, 0
    while i < n:
        j = min(n, i + step)
        part = slice(n - j, n - i) if from_end else slice(i, j)
        lit = (rgb[part] if axis == 0 else rgb[:, part]) > BAR_LEVEL
        if lit.ndim == 3:
            lit = lit.any(axis=2)
        frac = lit.mean(axis=1 - axis)
        if from_end:
            frac = frac[::-1]
        for d in np.flatnonzero(frac <= PRIVACY_LINE_BRIGHT) + i:
            if d - last > PRIVACY_GAP_PX:
                return last
            last = int(d) + 1
        if j - last > PRIVACY_GAP_PX:
            return last
        i, step = j, step * 2
    return last


def _identity_client_boxes(frame):
    """身份区在这一帧客户区中可能占据的范围 (l, t, r, b) 列表。

    16:9 客户区且四边都量不到暗带（_dark_band 为 0）时，与原来按整帧比例的结果逐像素
    相同。否则不依赖单帧检测给出的候选区域，而是遮住下面两类位置的外包：
    1. 所有与这一帧相容的居中有效画面：每侧黑边宽度不超过两侧暗带的较大者加
       BAR_SYMMETRY_PX（两侧都量不到暗带时为 0；一侧黑边里有字幕或控件时，另一侧
       仍限定宽度），有效画面从去掉这些黑边到整个客户区（含按整帧比例拉伸）。
       各坐标随黑边宽度线性变化，取两端即得外包；
    2. 按较短边等比缩放的 16:9 画面停靠在客户区任意位置（居中留边或贴角的宽屏、
       高屏布局，#46、#47 尚未确认）。16:9 客户区时就是整帧，与第 1 类相同。
    整帧暗或暗带占满时外包就是整帧，即全部遮住；非 8 位图像也整帧遮住。
    """
    import numpy as np
    from src.resolution import BAR_SYMMETRY_PX, _aspect_16_9
    height, width = frame.shape[:2]
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim not in (2, 3):
        return [(0, 0, width, height)]  # 无法判断暗带，整帧遮住
    rgb = frame if frame.ndim == 2 else frame[..., :3]

    def bound(axis, size):
        band = max(_dark_band(rgb, axis, False), _dark_band(rgb, axis, True))
        return min(size, band + BAR_SYMMETRY_PX) if band else 0
    bx, by = bound(1, width), bound(0, height)
    if not bx and not by and _aspect_16_9(width, height):
        return [_place(box, 0, 0, width, height) for box in IDENTITY_BOXES]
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
