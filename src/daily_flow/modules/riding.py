"""白日大道教堂北区。按当前客户区返回本帧需保持的按键，不操作输入设备。"""
import cv2 as cv
import numpy as np

NEEDS = tuple('ride_' + key for key in (
    'laps', 'time', 'hoof', 'shift', 'ms', 'zero', 'finish', 'title', 'stage', 'select',
    'map', 'chosen', 'confirm', 'first', 'second', 'ready', 'final', 'success', 'best',
    'continue', 'items', 'cost', 'skip', 'exit', 'again',
))
LAP_NEEDS = ('ride_lap00', 'ride_lap01', 'ride_lap_total', 'ride_half')


def _arrow(mask):
    # 赛道箭头尖端上下两臂的斜率相反。按方向累计对角线像素差，横向护栏会抵消。
    m = mask.astype(np.int16)
    diagonal = m[:-2, :-2] * m[2:, 2:] - m[2:, :-2] * m[:-2, 2:]
    grid = diagonal[:, 7:471].reshape(len(diagonal), -1, 16).sum(axis=2)
    # 相邻三列合并，以不同半径比较上、下两臂，优先正前方的近处路标。
    grid = grid[:, :-2] + grid[:, 1:-1] + grid[:, 2:]
    acc = np.vstack((np.zeros((1, grid.shape[1]), np.int32), np.cumsum(grid, axis=0, dtype=np.int32)))
    weights = 1 - np.abs(np.arange(grid.shape[1]) - 13) * .031
    best = (0, 0)
    for radius in (5, 10, 18, 28):
        top = acc[radius:-radius] - acc[:-radius*2]
        bottom = acc[radius:-radius] - acc[radius*2:]
        strength = np.minimum(abs(top), abs(bottom)) * (top * bottom > 0)
        scores = strength * weights
        # 画面边缘仍可看到上一弯的反向路标，避免据此向外侧转向。
        scores[:, :4] *= top[:, :4] > 0
        scores[:, -4:] *= top[:, -4:] < 0
        row, col = np.unravel_index(np.argmax(scores), scores.shape)
        score = int(scores[row, col])
        if score > best[0]:
            best = score, int(np.sign(top[row, col]))
    return best


def _rails(hsv):
    # 只取朝向消失点的两侧橙色护栏，投影到同一高度。
    mask = cv.inRange(hsv[86:189], (7, 135, 93), (25, 255, 255))
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((3, 5), np.uint8))
    lines = cv.HoughLinesP(mask, 1, np.pi/90, 30, minLineLength=60, maxLineGap=14)
    left, right = [], []
    if lines is not None:
        for x, y, r, b in lines.reshape(-1, 4).astype(float):
            if r-x < 35:
                continue
            slope = (b-y)/(r-x)
            if not .09 < abs(slope) < 1.4:
                continue
            pos = x + (45-y)/slope
            if slope < 0 and (r+x)/2 < 231 and 0 < pos < 230:
                left.append(pos)
            if slope > 0 and (r+x)/2 > 249 and 250 < pos < 480:
                right.append(pos)
    return (int(np.median(left)) if len(left) >= 3 else -1,
            int(np.median(right)) if len(right) >= 3 else -1)


def _course(frame):
    hsv = cv.cvtColor(cv.resize(frame, (480, 270)), cv.COLOR_BGR2HSV)
    roi = hsv[12:119]
    red = cv.inRange(roi, (169, 183, 117), (179, 255, 255)) | cv.inRange(roi, (0, 183, 117), (4, 255, 255))
    gold = cv.inRange(roi, (12, 112, 217), (30, 255, 255))
    return _arrow(red > 0), _arrow(gold > 0), _rails(hsv)


def _energy(frame):
    """估计底部绿条剩余百分比。右端是白色渐变，不能只数绿色像素。"""
    blue, green, red = frame[1034:1041, 787:1134, :3].mean(axis=0).T
    filled = (green > 169) & (blue > 113) & (red > 90)
    # 跳过压缩噪点，连续三列变暗才算终点。后方大片亮斑视为遮挡。
    dark = ~filled
    breaks = np.flatnonzero(dark[:-2] & dark[1:-1] & dark[2:])
    end = int(breaks[0]) if len(breaks) else len(filled)
    if filled[end+4:].sum() > 8:
        return None
    if end <= 5:
        return 0 if (green < 110).mean() > .90 else None
    left = min(62, end)
    if (green[:left] - red[:left] > 22).mean() < .58:
        return None
    return round(100*end/len(filled))


def _menu(frame, find):
    if find('stage', 90, 306, 354, 367) and find('select', 410, 307, 561, 369):
        step = find('first', 1644, 910, 1746, 995, .94)
        target = find('confirm', 1428, 916, 1605, 1001)
        label = '确认白日大道教堂北区'
    elif find('map', 1420, 19, 1792, 101):
        step = find('second', 1644, 910, 1746, 995, .94)
        target = find('confirm', 1428, 916, 1605, 1001)
        label = '确认赛道详情'
    elif find('chosen', 1401, 694, 1682, 766):
        step = find('final', 1640, 914, 1741, 997, .94)
        target = find('ready', 1421, 905, 1605, 988)
        if frame[927:976, 1575:1647, :3].mean() < 195:
            return {'page': 'unknown'}
        label = '使用当前骑手和坐骑'
    else:
        return {'page': 'unknown'}
    if not (step and target):
        return {'page': 'unknown'}
    return {'page': 'setup', 'click': target, 'label': label}


def _result(find, last):
    result = dict(page='result', won=True, again=None, next=None, last=last)
    if find('continue', 850, 980, 1062, 1057, .88):
        return {'page': 'score', 'click': (960, 1018), 'label': '成绩榜继续'}
    if find('cost', 730, 700, 1190, 772):
        # 另一个按钮消耗 25 空闲行程，永远不给调用方该坐标。
        skip = find('skip', 658, 949, 762, 1029, .91)
        if skip:
            return dict(result, skip=skip, label='跳过消耗空闲行程的奖励')
    elif find('items', 887, 474, 1033, 553):
        leave = find('exit', 658, 949, 762, 1029, .90)
        again = find('again', 1140, 949, 1294, 1029, .86)
        if leave and again:
            return dict(result, exit=leave, again=again, label='竞秘成功')
    return {'page': 'unknown'}


class Player:
    def __init__(self):
        self.last = None
        self.turn = 0
        self.stopped = 0
        self.boosting = False
        self.first_frames = 0
        self.crossing = False
        self.missed_lap = 0
        self.lap_result = None
        self.full_lap = None
        self.full_candidate = None
        self.full_frames = 0
        self.full_finished = False

    def _track_full_lap(self, find):
        first = find('lap00', 185, 123, 224, 151, .88)
        second = find('lap01', 185, 123, 224, 151, .88)
        total = find('lap_total', 215, 122, 255, 151, .85)
        lap = (1 if first else 2) if total and bool(first) != bool(second) else None
        if lap is None or (self.full_lap is not None and lap < self.full_lap):
            self.full_candidate = None
            self.full_frames = 0
            return None
        if lap != self.full_candidate:
            self.full_candidate = lap
            self.full_frames = 1
        else:
            self.full_frames = min(2, self.full_frames + 1)
        if self.full_frames < 2:
            return None
        self.full_lap = lap
        return lap

    def _clear_full_sample(self):
        self.full_candidate = None
        self.full_frames = 0


    def _lap(self, find):
        # 分子、分母各自核对。录像中先到 50%，稍后才计入第二圈。
        first = find('lap00', 185, 123, 224, 151, .88)
        second = find('lap01', 185, 123, 224, 151, .88)
        total = find('lap_total', 215, 122, 255, 151, .85)
        if not total or bool(first) == bool(second):
            self.missed_lap += 1
            if self.first_frames < 2:
                self.first_frames = 0
            if self.missed_lap < 3 and not self.crossing:
                return {'page': 'transition'}
            return {'page': 'lap_unknown', 'label': '圈数未能确认，已停止按键，请接管'}
        self.missed_lap = 0
        if first:
            if self.crossing:
                return {'page': 'lap_unknown', 'label': '圈数前后不一致，已停止按键，请接管'}
            self.first_frames = min(2, self.first_frames+1)
            return None if self.first_frames == 2 else {'page': 'transition'}
        if self.first_frames != 2:
            return {'page': 'lap_unknown', 'label': '当前已在第二圈，未接管比赛'}
        if not find('half', 37, 117, 122, 158, .90):
            return {'page': 'lap_unknown', 'label': '已进入第二圈但未核实过线进度，请接管'}
        if self.crossing:
            return {'page': 'lap_done', 'label': '首圈已结束，已停止按键，请手动接管第二圈'}
        self.crossing = True
        return {'page': 'transition'}

    def step(self, frame, task, hit):
        if self.lap_result is not None:
            return self.lap_result
        if frame is None or frame.shape[:2] != (1080, 1920):
            self.turn = 0
            self.boosting = False
            self._clear_full_sample()
            return {'page': 'unknown'}

        def find(key, x, y, r, b, threshold=.90):
            return hit('ride_' + key, x, y, r, b, threshold=threshold)

        config = getattr(task, 'config', {})
        single = config.get('仅测试首圈', False)
        verify = not single and config.get('两圈核验（实验）') is True
        if verify and self.full_finished:
            # 冲线后残留 HUD 不能重新触发按键。重赛由任务创建新 Player。
            if find('success', 866, 153, 1053, 244) and find('best', 1159, 240, 1313, 321):
                return _result(find, self.last)
            return {'page': 'finish', 'label': '已冲线，等待成绩'}
        if verify and self.full_lap == 2 and find('finish', 1157, 456, 1500, 621, .84):
            self.full_finished = True
            self.boosting = False
            return {'page': 'finish', 'label': '第二圈已冲线，等待成绩'}

        # 同时核实左上比赛状态与底部速度、右下操作标志。倒计时与冲线不输出任何按键。
        if (find('laps', 128, 111, 201, 167, .73)
                and find('time', 26, 160, 107, 214, .76)
                and find('hoof', 756, 956, 813, 1018, .84)
                and find('shift', 1803, 770, 1880, 825, .80)):
            if single:
                gate = self._lap(find)
                if gate is not None:
                    self.boosting = False
                    if gate['page'] != 'transition':
                        self.lap_result = gate
                    return gate
            if verify and self._track_full_lap(find) is None:
                self.boosting = False
                self.turn = 0
                return {'page': 'transition'}
            state = self._ride(frame, find)
            if verify:
                state['lap'] = self.full_lap
            return state
        self.turn = 0
        self.stopped = 0
        self.boosting = False
        self._clear_full_sample()
        if single and (self.first_frames or self.crossing):
            self.missed_lap += 1
            if self.missed_lap < 3 and not self.crossing:
                if self.first_frames == 1:
                    self.first_frames = 0
                return {'page': 'transition'}
            self.lap_result = {'page': 'lap_unknown', 'label': '比赛标记消失，已停止按键，请接管'}
            return self.lap_result
        if find('title', 73, 25, 341, 112):
            setup = _menu(frame, find)
            if 'click' in setup:
                # 选中赛道下方另有赛道，1/3 至 3/3 指赛前确认流程。
                self.last = False
            return setup
        if single:
            return {'page': 'unknown'}
        if find('success', 866, 153, 1053, 244) and find('best', 1159, 240, 1313, 321):
            if verify:
                # 重赛按钮按下后仍会短暂看到旧结算，等待新一局，且不点击旧成绩。
                if self.full_lap is None:
                    return {'page': 'transition'}
                return {'page': 'lap_unknown', 'label': '未同时核实第二圈与冲线，停止在结算页'}
            return _result(find, self.last)
        if find('finish', 1157, 456, 1500, 621, .84):
            return {'page': 'finish', 'label': '已冲线，等待成绩'}
        return {'page': 'unknown'}

    def _ride(self, frame, find):
        red, yellow, (left, right) = _course(frame[:, :, :3])
        sign = red if red[0] >= yellow[0] else yellow
        strong = sign[0] >= 19
        turn = 0
        label = '前行'
        if strong or (sign[0] >= 10 and sign[1] == self.turn):
            turn = sign[1]
            label = '红色路标' if sign is red else '黄色路标'
        elif left >= 0 and right >= 0 and right-left >= 105:
            delta = (left+right)/2 - 240
            if abs(delta) > 26:
                turn = 1 if delta > 0 else -1
                label = '护栏纠偏'
        elif left > 164 and right < 0:
            turn, label = 1, '避开左护栏'
        elif 0 <= right < 316 and left < 0:
            turn, label = -1, '避开右护栏'
        if not strong and turn and turn == -self.turn:
            turn, label = 0, '回正'
        self.turn = turn
        zero = find('zero', 802, 964, 870, 1009, .93)
        energy = _energy(frame)
        # 满条再起按，消耗期间保持，余量低、碰停或读数丢失时立即松开。
        # 转向只更换方向键，不打断已经开始的加速。
        self.boosting = bool(energy is not None and not zero
                             and (energy >= 99 or (self.boosting and energy > 8))
                             and find('ms', 859, 966, 931, 1018, .83))
        self.stopped = self.stopped + 1 if zero else 0
        if self.stopped >= 12:
            return {'page': 'stuck', 'label': '速度持续为零，请人工接管'}
        keys = ['w']
        if turn:
            keys.append('a' if turn < 0 else 'd')
            label += '左转' if turn < 0 else '右转'
        if self.boosting:
            keys.append('shift')
            label = label + '加速' if turn else '前行加速'
        return {'page': 'race', 'keys': tuple(keys), 'seconds': .12 if strong else .08,
                'label': label, 'energy': energy}
