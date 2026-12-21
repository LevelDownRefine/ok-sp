"""纯视觉测试配置，按 ok-script 3.0.26 接口构造。"""
import os
import re
import sys
from pathlib import Path

from src.vision import private_screenshot

VERSION = 'v0.0.32'
# 仅在 Mirror酱分配并核实资源 ID 后启用 OK 原生更新源。
MIRRORCHYAN_RID = 'Xicheng-Z_ok-sp'

# 来自实机核对的客户端标识。窗口标题可能带尾部空格，交给 OK 时保留原值。
GAME_EXE = 'SilverPalaceClient-Win64-Shipping.exe'
GAME_CLASS = 'UnrealWindow'


def game_window(windows, class_name, *, allow_missing=False):
    matches = [(hwnd, title, exe, path) for hwnd, title, exe, path in windows
               if exe.casefold() == GAME_EXE.casefold() and title.strip() == 'SilverPalace'
               and class_name(hwnd) == GAME_CLASS]
    if not matches and allow_missing:
        return None
    if not matches:
        raise RuntimeError('未找到白银之城。请打开游戏并保持窗口可见，然后重试连接。')
    if len(matches) != 1:
        raise RuntimeError('检测到多个游戏窗口。请只保留一个客户端，然后重试连接。')
    return matches[0]


def build_config(exe: str, hwnd_class: str = '', title: str = '', *, diagnostics=False, child_session=None) -> dict:
    exe = exe.strip()
    if not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+\.exe', exe, re.I):
        raise ValueError('请填写任务管理器中的实际进程文件名（含 .exe），不要填写路径。')
    windows = {
        'exe': [exe],
        'start_exe': False,
        'capture_method': ['WGC', 'BitBlt_RenderFull', 'BitBlt'],
        'require_bg': False,
    }
    if hwnd_class.strip():
        windows['hwnd_class'] = hwnd_class.strip()
    if title:
        windows['title'] = title
    return {
        'gui': {'type': 'qt', 'window_size': {'width': 1200, 'height': 800, 'min_width': 900, 'min_height': 560}},
        'gui_title': 'ok-sp助手',
        'gui_icon': 'assets/ok-sp.ico',
        'version': VERSION,
        'mirrorchyan_rid': MIRRORCHYAN_RID,
        'debug': False,
        'custom_tasks': False,
        'mcp': {'enabled': False},
        'config_folder': 'configs',
        'screenshots_folder': 'screenshots',
        'screenshot_processor': private_screenshot,
        'windows': windows,
        'my_app': ['src.preview', 'Preview'],
        'locale': 'zh_CN',
        'ocr': {'auto_simplify': True, 'default': {'lib': 'onnxocr', 'params': {'use_openvino': True}}},
        'template_matching': {'coco_feature_json': 'assets/features.json', 'template_folder': 'assets/templates'},
        'about': 'QQ 交流群 698130590\n基于 ok-script（Copyright 2026 ok-oldking）\nhttps://github.com/ok-oldking/ok-script',
        'links': {'default': {'github': 'https://github.com/Xicheng-Z/ok-sp'}},
        'onetime_tasks': [['src.tasks.DailyUnifiedTask', 'DailyUnifiedTask'],
                          ['src.tasks.AutoEstateTask', 'GameEstateTask']] if not diagnostics else [
                          ['src.tasks.ConnectionCheckTask', 'ConnectionCheckTask'],
                          ['src.tasks.PreviewTask', 'PreviewTask'], ['src.tasks.ScreenReadTask', 'ScreenReadTask'],
                          ['src.tasks.DailyReadTask', 'DailyReadTask'],
                          ['src.tasks.DailyRoundTask', 'DailyRoundTask'],
                          ['src.tasks.SignInTask', 'SignInTask'],
                          ['src.tasks.MailReadTask', 'MailReadTask'],
                          ['src.tasks.TrainingReadTask', 'TrainingReadTask'],
                          ['src.tasks.DailyInspectionTask', 'DailyInspectionTask'],
                          ['src.tasks.EstateTask', 'EstateTask']],
        'trigger_tasks': [],
        **({'child_session': child_session} if child_session is not None else {}),
    }


def child_session_config(resolution=(1920, 1080)) -> dict:
    """Opt-in configuration enabling ok-script's child-session capture and agent."""
    if not (isinstance(resolution, (tuple, list)) and len(resolution) == 2
            and all(type(n) is int for n in resolution) and resolution in ((1920, 1080),)):
        raise ValueError('子会话当前仅开放已核对的 1920×1080 分辨率')
    return {'resolution': tuple(resolution)}


def config_from_env() -> dict:
    return build_config(os.getenv('OK_SP_GAME_EXE', ''), os.getenv('OK_SP_WINDOW_CLASS', ''),
                        os.getenv('OK_SP_WINDOW_TITLE', ''), diagnostics=True)


def register_tasks(config, *, launcher=False, combat=False, activities=False):
    """按模式注册一次性任务，保留诊断模式的原有列表。

    参考 ok-nte@7b768a5 src/config.py 的 onetime_tasks（L237–242）。
    先筛选业务任务，再插入隐藏启动任务，使首个 CLI 业务任务排第二。

    Args:
        config: 原地更新的 OK 配置。
        launcher: 是否在首位注册启动任务。
        combat: 是否仅保留战斗任务。
        activities: 是否仅保留活动任务，优先级低于 combat。
    """
    tasks = config['onetime_tasks']
    if not any(item[1] == 'GameEstateTask' for item in tasks):
        return
    launch = [['src.tasks.LauncherTask', 'LauncherTask']] if launcher else []
    battle = ['src.tasks.CombatTask', 'CombatTask']
    events = [['src.tasks.ActivityTask', name] for name in ('CoffeeTask', 'VineTask', 'RidingTask')]
    if combat:
        config['onetime_tasks'] = [*launch, battle]
    elif activities:
        config['onetime_tasks'] = [*launch, *events]
    else:
        config['onetime_tasks'] = [
            *launch, *tasks, *events, battle,
            ['src.tasks.TrainingTask', 'TrainingTask'],
            ['src.tasks.HotelTask', 'HotelTask'],
        ]


def startup_config(script):
    """按启动模式准备任务和窗口配置。

    参考 ok-nte@7b768a5 src/config.py 的 onetime_tasks（L237–242）。
    SP 只给普通桌面 CLI 添加启动任务，避免操作子会话的宿主窗口。

    Args:
        script: 源码入口或打包程序的绝对路径，用于提权重启。

    Returns:
        dict | None: 应用配置。用户取消选窗时返回 None。

    Raises:
        RuntimeError: 子会话与所选启动模式冲突。
    """
    from ok.util.process import parse_arguments_to_map
    from src.windows import (choose, configure, connect_child_session, ensure_task_admin,
                             game_config, prepare_desktop)

    def flag(name):
        if name not in sys.argv:
            return False
        sys.argv.remove(name)
        return True

    child_session = flag('--child-session')
    tools = flag('--tools')
    diagnostic = os.getenv('OK_SP_GAME_EXE', '').strip()
    if child_session and (tools or diagnostic):
        raise RuntimeError('--child-session 不能与只读诊断入口同时使用')
    if tools:
        config = choose(tools=True)
    elif diagnostic:
        config = config_from_env()
    else:
        args = parse_arguments_to_map()
        launcher = bool(args['task']) and not child_session
        if child_session:
            if args['headless']:
                raise RuntimeError('--child-session 需要图形界面来显示 Child Session 页并启动子会话 agent')
            config = connect_child_session()
        elif launcher:
            if sys.platform == 'win32':
                ensure_task_admin(script)
            prepare_desktop()
            config = game_config()
        else:
            config = choose()
        if config:
            register_tasks(config, launcher=launcher, combat=flag('--combat'),
                           activities=flag('--activities'))

    if not config:
        return None
    configure(config)
    from ok import ConfigOption
    from ok.ui.qt.common.config import cfg, Language
    config['global_configs'] = [ConfigOption(
        '高级', default={'红藤重新识别次数': 3, '红藤重试次数': 3, '红藤重试间隔（秒）': 2},
        description='重新识别只读取新画面。补点限于红藤挑战入口和选牌。出牌、弃牌和领奖不重复提交。',
        config_type={'红藤重试次数': {'min': 1, 'max': 5},
                     '红藤重新识别次数': {'min': 1, 'max': 5},
                     '红藤重试间隔（秒）': {'min': 1, 'max': 5}},
    )]
    if not Path(cfg.path).exists():
        cfg.set_language(Language.CHINESE_SIMPLIFIED)
    return config
