"""离线回放（#70）：用本地录像或帧序列驱动真实识别与决策，只记录拟执行动作，不发送输入。

素材时间驱动模拟时钟：循环 sleep 推进时钟，下一次取帧给出时间不早于时钟的第一帧，
未 sleep 的复核读帧给出紧接的下一帧。帧号为解码顺序（从 0 起），时间单位为秒（素材时间戳）。
全程替身：不绑定窗口、不调用键鼠、不读写玩家配置与领取记录；不输出截图、原始 OCR、路径或视频，不联网。

  python -I tools/offline_replay.py vine  素材 [--fps 10] [--events 事件.csv] [--expect 预期.csv]
  python -I tools/offline_replay.py combat 素材.mp4 --client 0 0 1920 1080 [--start 30 --end 60]

素材：录像文件（.mp4/.mov/.mkv/.avi/.webm），图片目录（按文件名排序，需 --fps），
或清单 CSV（列 file,t_s；file 为清单所在目录内的相对路径，可重复引用同一张图）。
"""
import argparse
from contextlib import nullcontext
import csv
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # python -I 不把脚本目录或当前目录加入 sys.path
    sys.path.insert(0, str(ROOT))

VIDEO_SUFFIXES = {'.mp4', '.mov', '.mkv', '.avi', '.webm'}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.bmp', '.webp'}
CLIENT = (1080, 1920)
KINDS = {'unrecognised': '未识别', 'waiting': '等待', 'recognised': '已识别', 'action': '拟执行动作',
         'stop': '明确停止', 'end': '素材结束'}
EVENT_FIELDS = ('seq', 'kind', 'page', 'detail', 'frame', 't_s', 'last_frame', 'last_t_s', 'steps')
# 只记录这些固定文案的状态，不记录牌面、分数等 OCR 派生内容。
STATUS_KEYS = ('牌局状态', '重新识别')
VINE_CONFIG = {'总超时（秒）': 900, '末关额外次数': 0, '当前关为末关': False, '通关后进入下一关': False,
               '领取次数': 0}


class ReplayError(Exception):
    """素材或依赖问题。消息面向使用者，不含完整路径。"""


class MaterialEnd(Exception):
    """素材已读完。不是 RuntimeError，避免被业务代码当作可恢复的识别异常吞掉。"""


# ---------- 素材 ----------

def _imread(path):
    import cv2
    import numpy as np
    try:
        data = np.fromfile(str(path), np.uint8)
    except OSError:
        data = None
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data is not None and data.size else None
    if image is None:
        raise ReplayError(f'无法读取或解码图片：{path.name}')
    return image


def _client(image, box, where):
    if box is not None:
        from tools.combat_replay import client_crop
        try:
            return client_crop(image, box)
        except ValueError as error:
            raise ReplayError(f'{where}：{error}') from None
    if image.shape[:2] != CLIENT:
        raise ReplayError(f'{where}：画面 {image.shape[1]}×{image.shape[0]}，需 1920×1080 客户区或用 --client 指定裁切框')
    return image


def video_frames(path, box):
    import cv2
    if not callable(getattr(cv2, 'VideoCapture', None)):
        raise ReplayError('当前 OpenCV 缺少视频解码功能。请在单独安装 opencv-python-headless 的离线环境运行。')
    if box is None:
        raise ReplayError('录像需用 --client X Y W H 指定 1920×1080 客户区')
    from tools.combat_replay import _decoded
    capture = cv2.VideoCapture(str(path))
    try:
        try:
            yield from _decoded(capture, box)
        except ValueError as error:
            raise ReplayError(f'录像无法完整解码：{error}') from None
    finally:
        capture.release()


def image_frames(folder, fps, box):
    if not (isinstance(fps, (int, float)) and math.isfinite(fps) and fps > 0):
        raise ReplayError('图片目录需用 --fps 给出正的帧率（帧/秒）')
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
    if not files:
        raise ReplayError('图片目录中没有 PNG/JPEG/BMP/WebP 图片')
    for index, path in enumerate(files):
        yield index, round(index / fps, 6), _client(_imread(path), box, f'第 {index} 帧')


def manifest_frames(path, box):
    """清单 CSV：file,t_s。同一图片可多次引用（重复帧），每次取得独立的新数组。"""
    base = path.resolve().parent
    with open(path, encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith('#')))
    if not rows or any(k not in rows[0] for k in ('file', 't_s')):
        raise ReplayError('清单需含 file,t_s 两列且至少一行')
    cache, previous = {}, None
    for index, row in enumerate(rows):
        name = (row['file'] or '').strip()
        target = (base / name).resolve()
        if not name or Path(name).is_absolute() or base not in target.parents:
            raise ReplayError(f'清单第 {index} 行：file 须为清单目录内的相对路径')
        try:
            stamp = float(row['t_s'])
        except (TypeError, ValueError):
            stamp = math.nan
        if not math.isfinite(stamp) or stamp < 0 or (previous is not None and stamp <= previous):
            raise ReplayError(f'清单第 {index} 行：t_s 须为递增的非负秒数')
        previous = stamp
        if target not in cache:
            cache[target] = _client(_imread(target), box, f'清单第 {index} 行')
        # 重复引用同一张图时仍是另一次「捕获」：给出副本，不复用数组对象。
        yield index, round(stamp, 6), cache[target].copy()


def open_material(source, *, fps=None, box=None):
    source = Path(source)
    if source.is_dir():
        return 'frames', image_frames(source, fps, box)
    if source.is_file() and source.suffix.lower() == '.csv':
        return 'manifest', manifest_frames(source, box)
    if source.is_file() and source.suffix.lower() in VIDEO_SUFFIXES:
        return 'video', video_frames(source, box)
    raise ReplayError('素材须为本地录像、图片目录或清单 CSV')


def select(frames, start=0.0, end=None, every=1):
    """[start, end) 秒内每 every 帧取一帧，帧号保持解码序号。"""
    if type(every) is not int or every < 1:
        raise ReplayError('--every 须为正整数')
    if start < 0 or (end is not None and end <= start):
        raise ReplayError('起止时间须满足 0 ≤ start < end（秒）')
    kept = 0
    for index, stamp, image in frames:
        if stamp < start:
            continue
        if end is not None and stamp >= end:
            return
        if kept % every == 0:
            yield index, stamp, image
        kept += 1


# ---------- 模拟时钟与取帧 ----------

class Clock:
    def __init__(self, now=0.0):
        self.now = float(now)

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(0.0, float(seconds))


class Capture:
    """task.next_frame 替身：按模拟时钟从素材中取下一帧，同时更新 OK 捕获时间。"""

    def __init__(self, frames, executor):
        self._frames = iter(frames)
        self.executor = executor
        self._pending = next(self._frames, None)
        if self._pending is None:
            raise ReplayError('所选时间段内没有可用帧')
        self.clock = Clock(self._pending[1])
        self.current = (self._pending[0], self._pending[1])
        self.read = self.skipped = 0

    def next_frame(self):
        while True:
            item, self._pending = self._pending, None
            if item is None:
                item = next(self._frames, None)
            if item is None:
                raise MaterialEnd()
            if item[1] + 1e-9 >= self.clock.now:
                break
            self.skipped += 1  # 循环在等待期间错过的帧
        index, stamp, image = item
        self.clock.now = max(self.clock.now, stamp)
        self.current = (index, stamp)
        self.read += 1
        # FrameGate 要求捕获时间为正且递增。
        self.executor._last_frame_time = stamp + 1.0
        return image


# ---------- 事件 ----------

class Recorder:
    def __init__(self, where):
        self.where = where  # () -> (帧号, 秒)
        self.events = []

    def add(self, kind, page='', detail='', *, merge=True):
        frame, stamp = self.where()
        last = self.events[-1] if self.events else None
        if (merge and last and last['merge'] and (last['kind'], last['page'], last['detail']) == (kind, page, detail)):
            last.update(last_frame=frame, last_t_s=stamp, steps=last['steps'] + 1)
            return last
        event = dict(seq=len(self.events), kind=kind, page=page, detail=detail, frame=frame, t_s=stamp,
                     last_frame=frame, last_t_s=stamp, steps=1, merge=merge)
        self.events.append(event)
        return event

    def rows(self):
        return [{k: (f'{e[k]:.6f}' if k in ('t_s', 'last_t_s') else e[k]) for k in EVENT_FIELDS}
                for e in self.events]


def classify_vine(state):
    page = state.get('page', 'unknown')
    if page == 'unknown':
        return 'unrecognised', page, state.get('reason', '')
    if page == 'transition':
        return 'waiting', page, ''
    return 'recognised', page, state.get('label', '')


class Native:
    """键鼠替身：照真实 click_client 的顺序先复核、落位、再复核，然后只登记拟执行动作。"""

    def __init__(self, recorder, clock, window):
        self.recorder, self.clock = recorder, clock
        self.hwnd_window, self.target, self.size = window, window.hwnd, (1920, 1080)
        self.point = None
        self.last_action = None

    def check(self):
        pass

    def click_client(self, action, point, guard):
        x, y = point
        if not (0 <= x < 1920 and 0 <= y < 1080):
            raise RuntimeError('目标超出客户区')
        self.point = None
        guard()
        self.point = point
        self.clock.sleep(.045 if action == 'activity_hand' and y in (780, 938, 965) else .09)
        guard()
        self.last_action = self.recorder.add('action', action.removeprefix('activity_'), f'@{x},{y}', merge=False)
        return True

    def activity_keys(self, keys, seconds, guard, release_when=None):
        guard()
        self.last_action = self.recorder.add('action', 'keys', f"{'+'.join(keys)} {seconds:g}s", merge=False)

    def send_reward_esc(self, guard):
        guard()
        self.last_action = self.recorder.add('action', 'keys', 'esc', merge=False)


def run_vine(frames, features, *, config=None, text=None):
    """红藤：真实 run_activity 循环 + 真实 vine.Player，输入、窗口、记录均为替身。"""
    from unittest.mock import patch
    from src.daily_flow import activities
    from src.daily_flow.actions import acquire_window_lease
    from src.daily_flow.modules import activity_nav, vine

    NS = SimpleNamespace
    window = NS(hwnd=1)
    executor = NS(method=NS(hwnd_window=window), _last_frame_time=0, feature_set=features)
    capture = Capture(frames, executor)
    recorder = Recorder(lambda: capture.current)
    native = Native(recorder, capture.clock, window)

    def info_set(key, value):
        if key in STATUS_KEYS:
            recorder.add('waiting', 'status', f'{key}：{value}')
        elif key == '当前操作' and native.last_action is not None:
            native.last_action['detail'] = f"{value} {native.last_action['detail']}"
            native.last_action = None

    task = NS(executor=executor, next_frame=capture.next_frame, info_set=info_set, sleep=capture.clock.sleep,
              vine_retry={}, config=dict(VINE_CONFIG, **(config or {})))

    def make_player():
        player = vine.Player()
        real = player.step

        def step(frame, task, hit):
            state = real(frame, task, hit)
            recorder.add(*classify_vine(state))
            return state
        player.step = step
        return player

    # 领取与商店记录只用内存替身；领取次数固定为 0，不会进入领奖。
    journal = NS(assert_clear=lambda: None, has_pending=lambda: False)
    with patch.object(activities, 'monotonic', capture.clock.monotonic), \
            patch.object(activity_nav, 'monotonic', capture.clock.monotonic), \
            patch.object(activities, 'sleep', capture.clock.sleep), \
            (patch.object(vine, '_text', side_effect=text) if text else nullcontext()), \
            acquire_window_lease() as lease:
        try:
            status = activities.run_activity(task, native, lease, journal, 'vine', make_player,
                                             ['sp_auto_'+k for k in vine.NEEDS])
            recorder.add('stop', 'result', str(status), merge=False)
        except MaterialEnd:
            recorder.add('end', '', '', merge=False)
        except RuntimeError as error:
            recorder.add('stop', 'error', str(error), merge=False)
    return recorder, capture


def run_combat(frames, features, config):
    """战斗：逐帧调用真实 Player.step 与 Decision（tools/combat_replay.prompt_steps），只记拟派发。"""
    from tools.combat_replay import prompt_steps
    holder = {'at': (None, None)}
    recorder = Recorder(lambda: holder['at'])
    count = 0
    rows = prompt_steps(frames, features, config)
    while True:
        try:
            row = next(rows, None)
        except ValueError as error:  # 模板未加载
            raise ReplayError(f'战斗识别模板不可用：{error}') from None
        if row is None:
            break
        count += 1
        holder['at'] = (row['frame'], float(row['t_s']))
        action, page = row['action'], row['page']
        if row['error']:
            # 实机中该异常会停止战斗任务；回放记为明确停止后继续，便于统计。
            recorder.add('stop', 'error', row['error'])
        elif action:
            # 普攻是持续按住，连续帧合并为一段；其他动作每次单独记录，重复派发可见。
            recorder.add('action', page, action, merge=action == 'attack')
        elif page == 'unknown':
            recorder.add('unrecognised', page, '')
        elif row['parry'] or row['dodge']:
            recorder.add('waiting', page, 'parry' if row['parry'] else 'dodge')
        else:
            recorder.add('recognised', page, '')
    if not count:
        raise ReplayError('所选时间段内没有可用帧')
    recorder.add('end', '', '', merge=False)
    return recorder, SimpleNamespace(read=count, skipped=0)


# ---------- 预期与差异 ----------

def read_expected(path):
    """预期事件 CSV：列 kind,page,detail（detail 为空或 * 时不比）。也可直接用上次输出的事件 CSV。"""
    with open(path, encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith('#')))
    if rows and 'kind' not in rows[0]:
        raise ReplayError('预期事件 CSV 需含 kind 列')
    expected = []
    for number, row in enumerate(rows):
        kind = (row.get('kind') or '').strip()
        if kind not in KINDS:
            raise ReplayError(f'预期事件第 {number} 行：kind 须为 {"/".join(KINDS)}')
        expected.append(dict(kind=kind, page=(row.get('page') or '').strip(), detail=(row.get('detail') or '')))
    return expected


def _same(actual, wanted):
    return (actual['kind'] == wanted['kind'] and (wanted['page'] in ('', '*') or actual['page'] == wanted['page'])
            and (wanted['detail'] in ('', '*') or actual['detail'] == wanted['detail']))


def first_difference(events, expected, kinds=None):
    """按顺序比较（只比 kinds 中的类别）。全部一致返回 None，否则给出首个不一致的位置。"""
    kinds = set(kinds or KINDS)
    actual = [e for e in events if e['kind'] in kinds]
    wanted = [e for e in expected if e['kind'] in kinds]
    for i in range(max(len(actual), len(wanted))):
        a = actual[i] if i < len(actual) else None
        w = wanted[i] if i < len(wanted) else None
        if a is None or w is None or not _same(a, w):
            out = dict(index=i, expected=w and {k: w[k] for k in ('kind', 'page', 'detail')})
            out['actual'] = a and {k: a[k] for k in ('kind', 'page', 'detail', 'frame', 't_s', 'seq')}
            return out
    return None


def summary(mode, source_type, recorder, capture, *, start, end, every, expected=None, kinds=None):
    events = recorder.events
    counts = {k: sum(1 for e in events if e['kind'] == k) for k in KINDS}
    final = events[-1] if events else None
    result = dict(
        mode=mode, source=source_type, frame_unit='解码帧序号，从 0 起', time_unit='秒（素材时间戳）',
        start_s=start, end_s=end, every=every, frames_read=capture.read, frames_skipped=capture.skipped,
        events=len(events), counts=counts,
        actions=[dict(frame=e['frame'], t_s=e['t_s'], page=e['page'], detail=e['detail'])
                 for e in events if e['kind'] == 'action' and e['detail'] != 'attack'],
        outcome=final and dict(kind=final['kind'], page=final['page'], detail=final['detail'],
                               frame=final['frame'], t_s=final['t_s']),
    )
    if mode == 'combat':
        result['attack_segments'] = sum(1 for e in events if e['kind'] == 'action' and e['detail'] == 'attack')
    if expected is not None:
        diff = first_difference(events, expected, kinds)
        result.update(compared=sorted(set(kinds or KINDS)), matched=diff is None, first_difference=diff)
    return result


# ---------- 命令行 ----------

def _features():
    try:
        from tools.combat_replay import load_features
        return load_features(ROOT)
    except ImportError as error:
        raise ReplayError(f'缺少 ok-script（FeatureSet）：{error.name or error}。请在装有 ok-script 3.0.26 的环境运行。') from None


def main(argv=None, *, features=None, text=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', choices=('vine', 'combat'))
    parser.add_argument('source', type=Path, help='录像、图片目录或清单 CSV')
    parser.add_argument('--client', nargs=4, type=int, metavar=('X', 'Y', 'W', 'H'),
                        help='1920×1080 客户区裁切框；录像必填')
    parser.add_argument('--fps', type=float, help='图片目录的帧率（帧/秒）')
    parser.add_argument('--start', type=float, default=0.0, help='起始时间（秒，含）')
    parser.add_argument('--end', type=float, help='结束时间（秒，不含）')
    parser.add_argument('--every', type=int, default=1, help='时间段内每 N 帧取一帧')
    parser.add_argument('--events', type=Path, help='写出事件 CSV（新文件，不覆盖）')
    parser.add_argument('--expect', type=Path, help='预期事件 CSV；输出首个不一致位置')
    parser.add_argument('--compare', nargs='+', choices=tuple(KINDS), help='只比较这些类别（默认全部）')
    parser.add_argument('--enable', nargs='+', choices=('parry', 'dodge', 'attack'),
                        default=['parry', 'dodge', 'attack'], help='combat：开启的选项')
    args = parser.parse_args(argv)
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError as error:
        parser.error(f'缺少依赖 {error.name}：请在装有 numpy 与 opencv-python-headless 的 Python 3.12 环境运行')
    if args.events and os.path.lexists(args.events):
        parser.error('事件文件已存在，不覆盖；请换一个新文件名')
    # ok-script 默认把日志（含模板目录的完整路径）写到标准输出。回放期间停用 ok 日志器，只输出 JSON 摘要。
    import logging
    ok_log = logging.getLogger('ok')
    was_disabled, ok_log.disabled = ok_log.disabled, True
    try:
        expected = read_expected(args.expect) if args.expect else None
        source_type, frames = open_material(args.source, fps=args.fps, box=args.client)
        frames = select(frames, args.start, args.end, args.every)
        if features is None:
            features = _features()
        if args.mode == 'vine':
            recorder, capture = run_vine(frames, features, text=text)
        else:
            from src.daily_flow.modules import combat
            config = {combat.OPTIONAL['parry']: 'parry' in args.enable,
                      combat.OPTIONAL['dodge']: 'dodge' in args.enable,
                      combat.ATTACK: 'attack' in args.enable, '大招 Q': False, '技能 E': False}
            recorder, capture = run_combat(frames, features, config)
    except (ReplayError, FileNotFoundError) as error:
        message = str(error) if isinstance(error, ReplayError) else '找不到素材或预期事件文件'
        print(f'错误：{message}', file=sys.stderr)
        return 2
    finally:
        ok_log.disabled = was_disabled
    result = summary(args.mode, source_type, recorder, capture, start=args.start, end=args.end,
                     every=args.every, expected=expected, kinds=args.compare)
    if args.events:
        from tools.combat_replay import _export
        _export(args.events, recorder.rows(), EVENT_FIELDS)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 1 if expected is not None and not result['matched'] else 0


if __name__ == '__main__':
    sys.exit(main())
