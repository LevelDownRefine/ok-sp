"""连接自检（#67）：只读收集环境状态，给出逐项结论、建议和可复制的脱敏摘要。

分三层：
- `Snapshot` 是探测结果，只含数字和固定取值，不保存窗口标题、路径、句柄、PID 或异常原文。
- `evaluate` 是纯函数，把快照判成逐项结论；`summary` 生成可复制的摘要。
- `collect` 是薄探测层，复用 OK 和现有窗口查询；Windows 依赖只在 `windows_api` 内导入。

整个过程只查询，不发送键鼠、不切前台、不改窗口或分辨率、不启动游戏、不提权，
也不改动 `src.estate_live` 的绑定状态。
"""
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re

from src.config import GAME_EXE, VERSION, game_window
from src.resolution import unsupported_reason

PASS, FAIL, UNCHECKED, UNKNOWN, INFO = '通过', '异常', '未检查', '未知', '参考'

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / 'assets' / 'templates'
TEMPLATE_MANIFEST = ROOT / 'assets' / 'templates.sha256'

# 抽查客户区内这些位置最上层的窗口，与输入前的遮挡检查使用同一判定（WindowFromPoint）。
SAMPLE_POINTS = ((.5, .5), (.25, .25), (.75, .25), (.25, .75), (.75, .75))
CAPTURE_NAMES = {'WindowsGraphicsCaptureMethod': 'WGC', 'WindowsGraphicsCaptureHDRMethod': 'WGC HDR',
                 'BitBltCaptureMethod': 'BitBlt', 'ForegroundBitBltCaptureMethod': '前台 BitBlt',
                 'DesktopDuplicationCaptureMethod': '桌面复制', 'ChildSessionCaptureMethod': '子会话'}


@dataclass(frozen=True)
class Templates:
    expected: int = 0
    missing: int = 0
    mismatched: int = 0
    manifest: str = 'ok'        # ok / missing / unreadable
    audited: object = None      # True / False / None（无法对照审核摘要）


@dataclass(frozen=True)
class Snapshot:
    """None 表示没有检查到。各字段只接受数字或固定取值。"""
    windows_build: object = None
    process_count: object = None
    candidates: object = None
    minimized: object = None
    covered: object = None
    samples: int = len(SAMPLE_POINTS)
    game_level: object = None
    helper_level: object = None
    client: object = None
    scale: object = None
    wgc: object = None          # available / unavailable / unknown；None 为未检查
    capture: object = None      # ok / empty / error；None 为未检查
    capture_method: object = None
    frame: object = None
    templates: object = None
    failed: frozenset = field(default_factory=frozenset)  # 探测时出错的项目名，不含异常原文


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    status: str
    detail: str
    suggestion: str = ''


@dataclass(frozen=True)
class Report:
    items: tuple

    @property
    def failures(self):
        return tuple(item for item in self.items if item.status == FAIL)

    @property
    def overall(self):
        if self.failures:
            return f'发现 {len(self.failures)} 项异常'
        if any(item.status in (UNCHECKED, UNKNOWN) for item in self.items):
            return '未发现异常，部分项目未检查或未知'
        return '全部通过'


def _size(value):
    if (isinstance(value, (tuple, list)) and len(value) == 2
            and all(type(n) is int and n >= 0 for n in value)):
        return tuple(value)
    return None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _ratio(size):
    w, h = size
    return f'{w / h:.3f}' if h else '无效'


def _scale(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 10:
        return f'{round(value * 100)}%'
    return None


def _window_item(s):
    count, processes = _count(s.candidates), _count(s.process_count)
    if 'window' in s.failed or count is None:
        return Item('window', '游戏窗口', UNKNOWN if 'window' in s.failed else UNCHECKED,
                    '无法枚举窗口' if 'window' in s.failed else '未检查')
    if count == 0:
        if processes:
            return Item('window', '游戏窗口', FAIL, f'游戏进程在运行（{processes} 个），但没有可见的游戏窗口',
                        '等游戏完成加载、登录或更新，让窗口显示在桌面上（可最小化后再还原），然后重新检测。'
                        '如果游戏以管理员身份运行，请以管理员身份运行助手。')
        return Item('window', '游戏窗口', FAIL, '未找到游戏窗口' + ('，也未发现游戏进程' if processes == 0 else ''),
                    '先打开白银之城并进入游戏，保持窗口可见，然后重新检测。')
    if count > 1:
        return Item('window', '游戏窗口', FAIL, f'找到 {count} 个候选窗口',
                    '只保留一个游戏客户端，关闭多开或残留窗口后重新检测。助手不会在多个窗口中自行挑选。')
    return Item('window', '游戏窗口', PASS, '找到 1 个')


def _state_item(s, ready):
    if not ready:
        return Item('state', '窗口状态', UNCHECKED, '未找到唯一的游戏窗口')
    if 'state' in s.failed:
        return Item('state', '窗口状态', UNKNOWN, '无法读取窗口状态')
    if s.minimized is True:
        return Item('state', '窗口状态', FAIL, '已最小化',
                    '手动还原游戏窗口（自检不会替你切换或还原窗口），然后重新检测。')
    covered = _count(s.covered)
    if s.minimized is not False or covered is None:
        return Item('state', '窗口状态', UNKNOWN, '未能完成遮挡抽查')
    if covered:
        return Item('state', '窗口状态', FAIL, f'客户区 {s.samples} 个抽查点中有 {covered} 个被其他窗口遮挡或在屏幕外',
                    '把游戏窗口完整放在屏幕内，移开置顶的悬浮窗、录屏或聊天窗口，然后重新检测。'
                    '遮挡时自动任务会在输入前停止。')
    return Item('state', '窗口状态', PASS, f'未最小化，{s.samples} 个抽查点均为游戏窗口')


def _level_item(s, ready):
    if not ready:
        return Item('level', '权限级别', UNCHECKED, '未找到唯一的游戏窗口')
    game, helper = _count(s.game_level), _count(s.helper_level)
    if game is None or helper is None:
        which = '游戏' if game is None and helper is not None else '助手' if helper is None and game is not None else '游戏和助手'
        return Item('level', '权限级别', UNKNOWN, f'无法读取{which}的权限级别')
    if game > helper:
        return Item('level', '权限级别', FAIL, '游戏的权限级别高于助手',
                    '退出助手，右键 ok-sp.exe 选择「以管理员身份运行」，然后重新检测。助手不会自动提权。')
    return Item('level', '权限级别', PASS, '助手权限不低于游戏')


def _client_item(s, ready):
    if not ready:
        return Item('client', '客户区尺寸', UNCHECKED, '未找到唯一的游戏窗口')
    if s.minimized is True:
        return Item('client', '客户区尺寸', UNCHECKED, '窗口最小化时无法读取')
    size = _size(s.client)
    if size is None:
        return Item('client', '客户区尺寸', UNKNOWN, '无法读取客户区')
    w, h = size
    reason = unsupported_reason(size)
    detail = f'{w}×{h}，宽高比 {_ratio(size)}'
    if reason:
        return Item('client', '客户区尺寸', FAIL, f'{detail}；{reason}',
                    '在游戏设置里改为 16:9、无黑边的窗口或全屏，尺寸在 1280×720 至 3840×2160 之间，'
                    '然后重新检测。助手不会改动分辨率。')
    return Item('client', '客户区尺寸', PASS, detail)


def _scale_item(s, ready):
    scale = _scale(s.scale) if ready else None
    build = _count(s.windows_build)
    parts = []
    if scale:
        parts.append(f'显示缩放 {scale}')
    if build:
        parts.append(f'Windows build {build}')
    # 缩放和系统版本只作参考，不单独判为故障。
    return Item('scale', '缩放与系统', INFO if parts else UNKNOWN, '，'.join(parts) or '未读取到缩放信息')


def _wgc_item(s):
    if s.wgc is None:
        return Item('wgc', 'WGC 截图支持', UNCHECKED, '未检查')
    if s.wgc == 'available':
        return Item('wgc', 'WGC 截图支持', PASS, '系统可用')
    if s.wgc == 'unavailable':
        return Item('wgc', 'WGC 截图支持', FAIL, '系统 WGC 接口探测失败',
                    '自动任务需要 WGC 截图。请安装 Windows 更新后重启电脑，再重新检测；'
                    '仍失败时把本摘要发到交流群。')
    return Item('wgc', 'WGC 截图支持', UNKNOWN, '系统未给出探测结果')


def _capture_item(s, ready):
    method = s.capture_method if s.capture_method in CAPTURE_NAMES.values() else None
    suffix = f'，后端 {method}' if method else ''
    if s.capture is None:
        return Item('capture', '取帧', UNCHECKED,
                    '等待窗口里不取帧；可用 ok-sp.exe --tools 打开本地工具，点「窗口诊断（只读）」后运行「连接自检（只读）」任务')
    if not ready:
        return Item('capture', '取帧', UNCHECKED, '未找到唯一的游戏窗口')
    frame = _size(s.frame)
    if s.capture == 'ok' and frame and all(frame):
        return Item('capture', '取帧', PASS, f'收到 {frame[0]}×{frame[1]} 画面{suffix}')
    detail = '截图出错' if s.capture == 'error' else '没有收到画面'
    return Item('capture', '取帧', FAIL, detail + suffix,
                '确认游戏窗口未最小化，然后重启助手重新连接；仍失败时安装 Windows 更新、'
                '关闭会拦截截图的覆盖层或录屏软件，再重新检测。')


def _match_item(s, client_ready, capture):
    if capture.status != PASS:
        return Item('match', '客户区与截图尺寸', UNCHECKED, '没有可比较的画面')
    client, frame = _size(s.client), _size(s.frame)
    if not client_ready or client is None:
        return Item('match', '客户区与截图尺寸', UNCHECKED, '没有可比较的客户区尺寸')
    if client == frame:
        return Item('match', '客户区与截图尺寸', PASS, f'一致（{frame[0]}×{frame[1]}）')
    scale = _scale(s.scale)
    return Item('match', '客户区与截图尺寸', FAIL,
                f'客户区 {client[0]}×{client[1]}（{_ratio(client)}），截图 {frame[0]}×{frame[1]}（{_ratio(frame)}）'
                + (f'，显示缩放 {scale}' if scale else ''),
                '截图与客户区不一致时助手不会点击。请等窗口尺寸稳定、关闭录屏边框或外部缩放工具，'
                '重启助手重新连接后再检测；仍不一致时把本摘要发到交流群。')


def _template_item(s):
    t = s.templates
    if 'templates' in s.failed:
        return Item('templates', '识别模板', UNKNOWN, '无法读取模板目录')
    if not isinstance(t, Templates):
        return Item('templates', '识别模板', UNCHECKED, '未检查')
    fix = '模板缺失或被改动。请重新下载并解压完整的便携包到新目录（保留 configs 文件夹即可保留设置），然后重新检测。'
    if t.manifest == 'missing':
        return Item('templates', '识别模板', FAIL, '缺少模板清单', fix)
    if t.manifest != 'ok':
        return Item('templates', '识别模板', FAIL, '模板清单无法读取', fix)
    problems = []
    if t.missing:
        problems.append(f'缺少 {t.missing} 张')
    if t.mismatched:
        problems.append(f'{t.mismatched} 张内容与清单不符')
    if t.audited is False:
        problems.append('清单与审核版本不符')
    if problems:
        return Item('templates', '识别模板', FAIL, f'清单 {t.expected} 张；' + '，'.join(problems), fix)
    note = '' if t.audited else '；未能对照审核摘要'
    return Item('templates', '识别模板', PASS, f'清单内 {t.expected} 张齐全且校验一致{note}')


def evaluate(snapshot):
    s = snapshot
    window = _window_item(s)
    ready = window.status == PASS
    client = _client_item(s, ready)
    capture = _capture_item(s, ready)
    items = (window, _state_item(s, ready), _level_item(s, ready), client, _scale_item(s, ready),
             _wgc_item(s), capture, _match_item(s, client.status in (PASS, FAIL), capture), _template_item(s))
    return Report(items)


def _version():
    return VERSION if re.fullmatch(r'v\d+(\.\d+){0,3}', VERSION) else '未知版本'


def summary(report):
    """可复制的摘要：版本、总体结论和逐项状态。不含建议正文以外的任何环境原文。"""
    lines = [f'ok-sp {_version()} 连接自检（只读）', f'结论：{report.overall}']
    lines += [f'- {item.label}：{item.status}（{item.detail}）' for item in report.items]
    return '\n'.join(lines)


def details(report):
    """界面显示的完整结果：每个异常附处理建议。"""
    lines = [f'结论：{report.overall}', '']
    for item in report.items:
        lines.append(f'【{item.status}】{item.label}：{item.detail}')
        if item.suggestion:
            lines.append(f'    建议：{item.suggestion}')
    lines += ['', '本检查只读取状态，不发送键鼠、不切换窗口、不启动或修改游戏，也不提权。修正后可点「重新检测」。']
    return '\n'.join(lines)


# ---------- 探测层 ----------

def check_templates(folder=TEMPLATE_DIR, manifest=TEMPLATE_MANIFEST, audited_digest=None):
    """按 assets/templates.sha256 逐张校验随包模板；只返回计数，不返回文件名或路径。"""
    try:
        raw = Path(manifest).read_bytes()
    except FileNotFoundError:
        return Templates(manifest='missing')
    except OSError:
        return Templates(manifest='unreadable')
    if audited_digest is None:
        try:
            from tools.verify_release import TEMPLATE_MANIFEST as audited_digest
        except ImportError:
            audited_digest = None
    audited = None if audited_digest is None else hashlib.sha256(raw).hexdigest() == audited_digest
    try:
        rows = [row.split('  ') for row in raw.decode('ascii').splitlines() if row.strip()]
        if not rows or any(len(row) != 2 or not re.fullmatch(r'[0-9a-f]{64}', row[0])
                           or not re.fullmatch(r'[\w.-]+\.png', row[1]) for row in rows):
            raise ValueError
    except ValueError:
        return Templates(manifest='unreadable', audited=audited)
    missing = mismatched = 0
    for digest, name in rows:
        try:
            data = (Path(folder) / name).read_bytes()
        except FileNotFoundError:
            missing += 1
            continue
        except OSError:
            mismatched += 1
            continue
        if hashlib.sha256(data).hexdigest() != digest:
            mismatched += 1
    return Templates(len(rows), missing, mismatched, 'ok', audited)


def windows_api():
    """只读查询的最小集合。所有平台依赖在此导入；没有任何输入、前台或窗口修改接口。"""
    from types import SimpleNamespace
    import psutil
    import win32gui
    import win32process
    from ok.util import win32_window
    from src.estate_live import integrity

    def scale(hwnd):
        # OK 自带的只读几何查询：DPI 读取失败时它返回 0 尺寸和 1 倍，这里视为未知。
        bounds = win32_window.get_window_bounds(hwnd)
        return bounds[6] if bounds[4] and bounds[5] else None

    def processes():
        return sum(1 for p in psutil.process_iter(['name'])
                   if (p.info.get('name') or '').casefold() == GAME_EXE.casefold())

    return SimpleNamespace(
        windows=win32_window.find_all_visible_windows, class_name=win32gui.GetClassName,
        processes=processes, is_iconic=win32gui.IsIconic,
        client_size=lambda hwnd: tuple(win32gui.GetClientRect(hwnd)[2:]),
        client_to_screen=win32gui.ClientToScreen, window_from_point=win32gui.WindowFromPoint,
        pid=lambda hwnd: win32process.GetWindowThreadProcessId(hwnd)[1],
        integrity=integrity, own_pid=os.getpid, scale=scale,
        wgc=win32_window.windows_graphics_available, build=lambda: win32_window.WINDOWS_BUILD_NUMBER)


def _unique(api):
    rows = list(api.windows())
    matches = []
    for row in rows:
        try:
            matches.append(game_window([row], api.class_name))
        except RuntimeError:
            continue
    return matches


def collect(api=None, *, frame_probe=None, templates=check_templates):
    """收集一份快照。frame_probe 只在 OK 已连接时提供，返回 (状态, 后端名, (宽, 高))。"""
    api = api or windows_api()
    failed, values = set(), {}

    def attempt(name, probe):
        try:
            return probe()
        except Exception:  # 只记录哪一项失败，不保留原文（可能含路径或标题）
            failed.add(name)
            return None

    values['windows_build'] = attempt('build', api.build)
    values['process_count'] = attempt('process', api.processes)
    matches = attempt('window', lambda: _unique(api))
    values['candidates'] = None if matches is None else len(matches)
    if matches is not None and len(matches) == 1:
        hwnd = matches[0][0]
        values['minimized'] = attempt('state', lambda: bool(api.is_iconic(hwnd)))
        if values['minimized'] is False:
            size = attempt('client', lambda: api.client_size(hwnd))
            values['client'] = _size(size)

            def covered():
                w, h = values['client']
                points = [api.client_to_screen(hwnd, (int(w * x), int(h * y))) for x, y in SAMPLE_POINTS]
                return sum(1 for point in points if api.window_from_point(point) != hwnd)
            if values['client'] and all(values['client']):
                values['covered'] = attempt('state', covered)
            values['scale'] = attempt('scale', lambda: api.scale(hwnd))
        values['game_level'] = attempt('level', lambda: api.integrity(api.pid(hwnd)))
    values['helper_level'] = attempt('level', lambda: api.integrity(api.own_pid()))
    wgc = attempt('wgc', api.wgc)
    values['wgc'] = 'available' if wgc is True else 'unavailable' if wgc is False and 'wgc' not in failed else 'unknown'
    if frame_probe is not None:
        result = attempt('capture', lambda: tuple(frame_probe()))
        if result is None or len(result) != 3:
            values['capture'] = 'error'
        else:
            status, method, frame = result
            values['capture'] = status if status in ('ok', 'empty', 'error') else 'error'
            values['capture_method'] = CAPTURE_NAMES.get(method) if isinstance(method, str) else None
            values['frame'] = _size(frame)
    values['templates'] = attempt('templates', templates)
    values['failed'] = frozenset(failed)
    return Snapshot(**values)


def run_check(api=None, **kwargs):
    report = evaluate(collect(api, **kwargs))
    return report, details(report), summary(report)


def show_dialog(parent=None, check=run_check):
    """等待窗口里的只读自检对话框：显示结果，提供「重新检测」和「复制摘要」。"""
    from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QPlainTextEdit, QPushButton,
                                   QVBoxLayout)
    dialog = QDialog(parent)
    dialog.setWindowTitle('ok-sp助手 · 连接自检（只读）')
    layout = QVBoxLayout(dialog)
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setMinimumSize(560, 360)
    layout.addWidget(text)
    row = QHBoxLayout()
    layout.addLayout(row)
    state = {'summary': ''}

    def refresh():
        try:
            _, body, brief = check()
        except Exception:  # 不把异常原文显示到可复制区域
            body, brief = '自检本身出错，未能完成。请重启助手后再试。', f'ok-sp {_version()} 连接自检（只读）\n结论：自检出错'
        state['summary'] = brief
        text.setPlainText(body)

    rerun = QPushButton('重新检测')
    rerun.setAutoDefault(False)
    rerun.clicked.connect(refresh)
    copy = QPushButton('复制摘要')
    copy.setAutoDefault(False)
    copy.clicked.connect(lambda: QApplication.clipboard().setText(state['summary']))
    close = QPushButton('关闭')
    close.clicked.connect(dialog.reject)
    for button in (rerun, copy, close):
        row.addWidget(button)
    dialog.rerun, dialog.copy, dialog.text, dialog.state = rerun, copy, text, state
    refresh()
    return dialog
