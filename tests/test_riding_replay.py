"""#28 脱敏演示回放：用真实 OK FeatureSet、unique_hit 和骑术识别代码逐帧核对四条赛道。

不提交录像或帧。下载 #28 的四段录像（ride-06-financial.mp4 等）到同一目录后运行：
  RIDE_VIDEOS=<目录> python -m unittest tests.test_riding_replay -v
  RIDE_VIDEOS=<目录> python -m tests.test_riding_replay     # 打印逐赛道统计，含 06、10 的强制赛中回放
需要 ok-script 与可解码 MP4 的 OpenCV；缺任何一项或录像不全时跳过。每段约 2–4 分钟。
回放只说明识别结果；录像是人工驾驶，按键建议不代表实机完赛。
"""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.environ.get('RIDE_VIDEOS', '')
VIDEOS = {6: 'ride-06-financial.mp4', 7: 'ride-07-daylight.mp4', 8: 'ride-08-company.mp4', 10: 'ride-10-bridge.mp4'}
STEP = 2  # 15 帧/秒。LOST_LIMIT 等按帧计数，07 在此采样下无误停，作为对照。
TRACK_KEYS = ('stage', 'map', 'chosen')


def _ready():
    if not FOLDER or not all(os.path.isfile(os.path.join(FOLDER, v)) for v in VIDEOS.values()):
        return '未设置 RIDE_VIDEOS 或缺少 #28 录像'
    try:
        import cv2
        from ok.feature.FeatureSet import FeatureSet  # noqa: F401
    except Exception as error:  # 便携包和 Linux 测试环境可能没有 ok-script 或视频解码
        return f'缺少 ok-script 或 OpenCV：{error}'
    capture = cv2.VideoCapture(os.path.join(FOLDER, VIDEOS[7]))
    if not capture.isOpened():
        return 'OpenCV 无法解码 MP4'
    return ''


def _features():
    from ok.feature.FeatureSet import FeatureSet
    return FeatureSet(False, os.path.join(ROOT, 'assets', 'features.json'), 0, 0,
                      template_folder=os.path.join(ROOT, 'assets', 'templates'))


def replay(tid, step=STEP):
    """逐帧运行 Player（按设置）与强制开放赛中识别的 Player，并记录圈数与赛前模板命中。"""
    import cv2
    from dataclasses import replace
    from src.daily_flow.modules import riding_tracks
    from src.daily_flow.modules.riding import Player, _course
    from src.daily_flow.template_match import Feature, unique_hit
    track = riding_tracks.TRACKS[tid]
    task = SimpleNamespace(config={riding_tracks.OPTION: track.name, '仅测试首圈': False})
    features = _features()
    player, forced = Player(), Player()
    own = {getattr(riding_tracks.EVIDENCE[tid], k) for k in TRACK_KEYS}
    boxes = {'stage': riding_tracks.STAGE_BOX, 'map': riding_tracks.MAP_BOX, 'chosen': riding_tracks.CHOSEN_BOX}
    others = [(getattr(riding_tracks.EVIDENCE[t.id], k), boxes[k]) for t in riding_tracks.REWARD
              for k in TRACK_KEYS]
    out = SimpleNamespace(events=[], forced=[], laps=[], foreign=[], own_hits=set(), race=0, lost=0, keys=set())
    open_race = {tid: replace(riding_tracks.EVIDENCE[tid], race_ready=True)}
    capture = cv2.VideoCapture(os.path.join(FOLDER, VIDEOS[tid]))
    index, raced = -1, False
    while True:
        ok, frame = capture.read()
        index += 1
        if not ok:
            break
        if index % step:
            continue
        seconds = round(index / 30, 2)
        features.check_size(frame)

        def hit(name, x, y, r, b, threshold=.90, frame=frame):
            return unique_hit(frame, features, Feature('sp_auto_'+name, (x/1920, y/1080, r/1920, b/1080)), threshold)

        state = player.step(frame, task, hit)
        out.events.append((seconds, state['page'], state.get('label')))
        if 'keys' in state:
            out.keys.add((state['keys'], state['seconds']))
        with patch.dict(riding_tracks.EVIDENCE, open_race):
            view = forced.step(frame, task, hit)
        out.forced.append((seconds, view['page'], view.get('label')))
        if view['page'] == 'race':
            raced = True
            out.race += 1
            red, gold, (left, right) = _course(frame[:, :, :3])
            out.lost += max(red[0], gold[0]) < 10 and left < 0 and right < 0
            lap = tuple(bool(hit('ride_'+k, *box)) for k, box in (
                ('lap00', (185, 123, 224, 151, .88)), ('lap01', (185, 123, 224, 151, .88)),
                ('lap_total', (215, 122, 255, 151, .85)), ('half', (37, 117, 122, 158, .90))))
            out.laps.append((seconds, lap))
        if not raced and hit('ride_title', 73, 25, 341, 112):
            # 赛前页：其他赛道的选中行、详情和出赛名一律不得命中。
            for key, box in others:
                if hit(key, *box):
                    if key in own:
                        out.own_hits.add(key)
                    else:
                        out.foreign.append((seconds, key))
    return out


def _labels(events, page):
    seen = []
    for _, kind, label in events:
        if kind == page and label not in seen:
            seen.append(label)
    return seen


@unittest.skipIf(_ready(), _ready() or '')
class RidingReplayTests(unittest.TestCase):
    runs = {}

    @classmethod
    def run_of(cls, tid):
        if tid not in cls.runs:
            cls.runs[tid] = replay(tid)
        return cls.runs[tid]

    def test_setup_pages_confirm_only_the_recorded_track(self):
        from src.daily_flow.modules import riding_tracks
        for tid in VIDEOS:
            with self.subTest(track=tid):
                run, track = self.run_of(tid), riding_tracks.TRACKS[tid]
                self.assertEqual(run.foreign, [])
                self.assertEqual(len(run.own_hits), 3)
                self.assertEqual(_labels(run.events, 'setup')[:2], ['确认' + track.name, '确认赛道详情'])
                stuck = _labels(run.events, 'stuck')
                if riding_tracks.EVIDENCE[tid].race_ready:
                    self.assertIn('使用当前骑手和坐骑', _labels(run.events, 'setup'))
                    self.assertEqual(stuck, [])
                else:
                    # 06、10：赛前三页核对通过，但赛中识别未验证，第 3 页不开赛，比赛中也不接管。
                    self.assertEqual(stuck[0], f'已核对{track.title}，赛中识别尚未按该赛道验证，未开赛')
                    self.assertEqual(stuck[1:], [f'{track.title}的赛中识别尚未验证，未接管比赛'])
                    self.assertEqual(run.keys, set())

    def test_verified_tracks_race_to_settlement_within_input_contract(self):
        from src.daily_flow.modules import riding_tracks
        from src.daily_flow.modules.riding_input import _ALLOWED
        for tid in (t.id for t in riding_tracks.REWARD if riding_tracks.EVIDENCE[t.id].race_ready):
            with self.subTest(track=tid):
                run = self.run_of(tid)
                pages = [page for _, page, _ in run.events]
                self.assertEqual(_labels(run.events, 'stuck'), [])
                self.assertGreater(pages.count('race'), 2000)
                self.assertLess(run.lost / run.race, .25)
                order = [pages.index(p) for p in ('race', 'finish', 'score')]
                self.assertEqual(order, sorted(order))
                self.assertTrue(run.keys)
                for keys, seconds in run.keys:
                    self.assertIn(keys, _ALLOWED)
                    self.assertIn(seconds, (.08, .12))

    def test_first_lap_crossing_is_read_on_every_track(self):
        for tid in VIDEOS:
            with self.subTest(track=tid):
                laps = self.run_of(tid).laps
                states = [lap for _, lap in laps if lap[2]]
                self.assertFalse(any(first and second for first, second, _, _ in states))
                first = [i for i, lap in enumerate(states) if lap[0]]
                second = [i for i, lap in enumerate(states) if lap[1]]
                self.assertTrue(first and second)
                # 先 00 后 01，只切换一次；过线前后各有 50% 标记。
                self.assertLess(max(first), min(second))
                self.assertTrue(any(lap[3] for lap in states[max(first)-3:min(second)+3]))


def main():
    from src.daily_flow.modules import riding_tracks
    for tid in VIDEOS:
        run = replay(tid)
        forced = [page for _, page, _ in run.forced]
        crossing = next((s for s, lap in run.laps if lap[1] and lap[2]), None)
        print(f'{tid:02d} 赛前页={_labels(run.events, "setup")} 停止={_labels(run.events, "stuck")}')
        print(f'   强制开放赛中识别：比赛帧 {run.race}，无路标无护栏 {run.lost} '
              f'({run.lost / max(run.race, 1):.0%})，误停 {_labels(run.forced, "stuck")[:2]}')
        print(f'   首圈过线 {crossing}s；结算页 {[p for p in ("finish", "score", "result") if p in forced]}；'
              f'race_ready={riding_tracks.EVIDENCE[tid].race_ready}；他道模板命中 {run.foreign[:3]}')


if __name__ == '__main__':
    reason = _ready()
    print(reason) if reason else main()
