"""清理识别结果中的空白文字块。"""
from collections.abc import Iterable


def private_screenshot(frame):
    """屏蔽简中 PC 画面的身份区，仅处理保存和预览副本。"""
    if frame is None:
        return None
    masked = frame.copy()
    height, width = masked.shape[:2]
    # 左下 UID、菜单的头像和昵称、左上账号栏及右上登录信息。
    for l, t, r, b in ((0, 995, 530, 1080), (0, 0, 824, 336), (1430, 0, 1920, 117)):
        block = masked[t*height//1080:(b*height+1079)//1080,
                       l*width//1920:(r*width+1919)//1920]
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
