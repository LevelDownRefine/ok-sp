"""可独立调用的 OK FeatureSet 单目标匹配。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    name: str
    region: tuple[float, float, float, float]  # x0,y0,x1,y1

def valid_point(point):
    return (isinstance(point, tuple) and len(point) == 2
            and all(type(v) is int for v in point)
            and 0 <= point[0] < 1920 and 0 <= point[1] < 1080)


def unique_hit(frame, features, spec, threshold=.92, *, gray=False):
    """Only existing OK FeatureSet; no OCR, image saves, or diagnostic output."""
    if not features or not features.check_size(frame) or not features.feature_exists(spec.name):
        return None
    x, y, r, b = spec.region
    h, w = frame.shape[:2]
    import cv2
    template = features.feature_dict[spec.name].mat
    if (template.shape[0] > (b-y)*h or template.shape[1] > (r-x)*w
            or max(v[0] for v in cv2.meanStdDev(template)[1]) < 5):
        raise RuntimeError('无效视觉模板')
    # Existing matcher receives normalized region; reject clipped/ambiguous results.
    hits = features.find_feature(frame, spec.name, threshold=threshold,
                                 x=x, y=y, to_x=r, to_y=b, limit=2,
                                 **({'use_gray_scale': True} if gray else {})) or ()
    if len(hits) > 1:
        raise RuntimeError('视觉目标存在多个匹配')
    if not hits:
        return None
    hit = hits[0]
    h, w = frame.shape[:2]
    if (hit.width <= 0 or hit.height <= 0 or
            not (x*w <= hit.x and hit.x+hit.width <= r*w and
                 y*h <= hit.y and hit.y+hit.height <= b*h)):
        return None
    p = (round((hit.x+hit.width/2)*1920/w), round((hit.y+hit.height/2)*1080/h))
    return p if valid_point(p) else None
