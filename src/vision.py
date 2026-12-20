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
# 前提是黑边各通道都不超过 BAR_LEVEL；灰色、深蓝等非纯黑留边量不到（已知限度）。
PRIVACY_LINE_BRIGHT = 0.30
PRIVACY_GAP_PX = 48
# 最外一条线各通道起伏都不超过此值时视为可能的“细亮边”，其下可能藏着 1–2 像素黑边。
RING_RANGE = 8
EDGE_STRIP_PX = 64  # 先读的贴边线数，须大于 PRIVACY_GAP_PX


def _lit_counts(rgb):
    """每行、每列亮于 BAR_LEVEL 的像素数（按各通道最大值判断）。"""
    import numpy as np
    from src.resolution import BAR_LEVEL
    peak = rgb
    if rgb.ndim == 3:
        peak = rgb[..., 0]
        for c in range(1, rgb.shape[2]):
            peak = np.maximum(peak, rgb[..., c])
    lit = peak > BAR_LEVEL
    return lit.sum(axis=1, dtype=np.int64), lit.sum(axis=0, dtype=np.int64)


def _edge_bands(rgb):
    """四边暗带宽度 (上, 下, 左, 右)。先只读贴边的 EDGE_STRIP_PX 条线；暗带在其中已能
    确定（其后紧跟超过 PRIVACY_GAP_PX 条不像黑边的线）时不再读整帧，否则整帧读一遍。"""
    h, w = rgb.shape[:2]
    strips = ((rgb[:EDGE_STRIP_PX], 0, w), (rgb[::-1][:EDGE_STRIP_PX], 0, w),
              (rgb[:, :EDGE_STRIP_PX], 1, h), (rgb[:, ::-1][:, :EDGE_STRIP_PX], 1, h))
    bands = []
    for strip, axis, length in strips:
        counts = _lit_counts(strip)[axis]
        band = _band(counts, length)
        if band + PRIVACY_GAP_PX >= counts.size and counts.size < (h, w)[axis]:
            break  # 贴边条带内无法确定
        bands.append(band)
    else:
        return tuple(bands)
    rows, cols = _lit_counts(rgb)
    return (_band(rows, w), _band(rows[::-1], w), _band(cols, h), _band(cols[::-1], h))


def _band(counts, length):
    """counts 为从边缘向内每条线的亮像素数，length 为每条线的像素数。返回暗带宽度：
    最后一条像黑边的线到边缘的距离，其间每段不像黑边的线都不超过 PRIVACY_GAP_PX。"""
    import numpy as np
    dark = np.flatnonzero(counts / length <= PRIVACY_LINE_BRIGHT)
    if not dark.size:
        return 0
    starts = np.concatenate(([0], dark[:-1] + 1))
    gaps = np.flatnonzero(dark - starts > PRIVACY_GAP_PX)
    k = int(gaps[0]) if gaps.size else dark.size
    return int(dark[k - 1]) + 1 if k else 0


def _dark_band(rgb, axis, from_end):
    """从一侧边缘量起的暗带宽度（axis=0 为上/下，1 为左/右）；返回 0 表示边缘附近
    PRIVACY_GAP_PX 条线内没有像黑边的线。"""
    top, bottom, left, right = _edge_bands(rgb)
    return ((top, bottom), (left, right))[axis][bool(from_end)]


def _ring_like(rgb):
    """四边最外一条线是否有一条近乎单色（各通道起伏 ≤ RING_RANGE）。这样的细边下面
    可能盖着 1–2 像素的黑边，单帧量不出来。"""
    for line in (rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]):
        line = line.reshape(line.shape[0], -1)
        if int((line.max(axis=0).astype(int) - line.min(axis=0)).max()) <= RING_RANGE:
            return True
    return False


def _bar_limit(band, size):
    """一个方向的黑边宽度上限。量到暗带时，紧贴画面内沿的亮内容（≤ PRIVACY_GAP_PX
    条线）可能让暗带量短，上限再加 PRIVACY_GAP_PX；都再加 BAR_SYMMETRY_PX 容差。"""
    from src.resolution import BAR_SYMMETRY_PX
    extra = PRIVACY_GAP_PX + BAR_SYMMETRY_PX if band else BAR_SYMMETRY_PX
    return min(size, band + extra)


def _other_axis_limit(min_span, size, ratio):
    """画面另一边最短为 min_span 时，16:9（含 0.5% 容差）画面在本轴的黑边上限。"""
    import math
    from src.resolution import BAR_SYMMETRY_PX
    if min_span <= 0:
        return size
    span = min_span * ratio * (1 - 1/200)
    return max(0, min(size, math.ceil((size - span) / 2) + BAR_SYMMETRY_PX))


def _identity_client_boxes(frame):
    """身份区在这一帧客户区中可能占据的范围 (l, t, r, b) 列表。

    16:9 客户区、四边都量不到暗带且最外一圈不像单色细边时，与原来按整帧比例的结果
    逐像素相同。否则遮住下面两类位置的外包：
    1. 居中的有效画面：每侧黑边宽度不超过两侧暗带的较大者加 BAR_SYMMETRY_PX（量不到
       暗带时也加，覆盖藏在细亮边下的 1–2 像素黑边），有效画面从去掉这些黑边到整个
       客户区（含按整帧比例拉伸）。各坐标随黑边宽度线性变化，取两端即得外包。
       一侧黑边里有字幕时，另一侧暗带仍限定宽度；这只对居中画面成立，画面偏向一侧、
       另一侧黑边里又有亮内容时会低估（已知限度）；
    2. 按较短边等比缩放的 16:9 画面停靠在客户区任意位置（居中留边或贴角的宽屏、
       高屏布局，#46、#47 尚未确认）。16:9 客户区时就是整帧，与第 1 类相同。
    整帧暗或暗带占满时外包就是整帧，即全部遮住；非 8 位或空图像也整帧遮住。
    """
    import numpy as np
    from src.resolution import BAR_SYMMETRY_PX, _aspect_16_9
    height, width = frame.shape[:2]
    if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim not in (2, 3)
            or not frame.size):
        return [(0, 0, width, height)]  # 无法判断暗带，整帧遮住
    rgb = frame if frame.ndim == 2 else frame[..., :3]
    top, bottom, left, right = _edge_bands(rgb)
    bx, by = max(left, right), max(top, bottom)
    if not bx and not by and _aspect_16_9(width, height) and not _ring_like(rgb):
        return [_place(box, 0, 0, width, height) for box in IDENTITY_BOXES]
    bx, by = _bar_limit(bx, width), _bar_limit(by, height)
    # 居中 16:9 画面：一轴的黑边上限决定画面最小宽（高），由此推出另一轴黑边的上限。
    # 两种上限各依赖不同前提（黑边够暗 / 画面为 16:9），取较大者。
    bx, by = (max(bx, _other_axis_limit(height - 2*by, width, 1920/1080)),
              max(by, _other_axis_limit(width - 2*bx, height, 1080/1920)))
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
