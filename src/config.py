"""白银之城的 OK 配置、任务列表和启动模式。"""
import os
import re
import sys
from pathlib import Path

from src.vision import private_screenshot

VERSION = 'v0.0.33'
# 仅在 Mirror酱分配并核实资源 ID 后启用 OK 原生更新源。
MIRRORCHYAN_RID = 'Xicheng-Z_ok-sp'

# 来自实机核对的客户端标识。窗口标题可能带尾部空格，交给 OK 时保留原值。
GAME_EXE = 'SilverPalaceClient-Win64-Shipping.exe'
GAME_CLASS = 'UnrealWindow'
GAME_TITLE_RE = re.compile(r'^\s*SilverPalace\s*\Z')


def game_window(windows, class_name, *, allow_missing=False):
    matches = [(hwnd, title, exe, path) for hwnd, title, exe, path in windows
               if exe.casefold() == GAME_EXE.casefold() and title.strip() == 'SilverPalace'
               and class_name(hwnd) == GAME_CLASS]
    if not matches and allow_missing:
        return None
    if not matches:
        if allow_missing:
            return None
        raise RuntimeError('未找到白银之城。请打开游戏并保持窗口可见，然后重试连接。')
    if len(matches) != 1:
        raise RuntimeError('检测到多个游戏窗口。请只保留一个客户端，然后重试连接。')
    return matches[0]


def build_config(exe: str, hwnd_class: str = '', title: str | re.Pattern = '', *, diagnostics=False, child_session=None) -> dict:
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
        if not isinstance(title, (str, re.Pattern)):
            raise ValueError('窗口标题必须是字符串或正则表达式。')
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


def register_tasks(config, *, combat=False, activities=False):
    """按所选模式设置一次性任务，保留原有编号与只读诊断列表。

    Args:
        config: 将要传给 OK 的配置。
        combat: 仅注册战斗任务，优先于活动模式。
        activities: 仅注册活动任务。
    """
    tasks = config['onetime_tasks']
    if not any(item[1] == 'GameEstateTask' for item in tasks):
        return
    if combat:
        config['onetime_tasks'] = [['src.tasks.CombatTask', 'CombatTask']]
        return
    if activities:
        tasks.clear()
    # 入口不依赖目录扫描。各任务运行时仍由 OK 校验必需的模板。
    for name in ('CoffeeTask', 'VineTask', 'RidingTask'):
        tasks.append(['src.tasks.ActivityTask', name])
    if not activities:
        tasks.append(['src.tasks.CombatTask', 'CombatTask'])
        tasks.append(['src.tasks.TrainingTask', 'TrainingTask'])
        tasks.append(['src.tasks.HotelTask', 'HotelTask'])


def startup_config(script: Path) -> dict | None:
    """选择运行模式，按需加载 Windows、OK 和 Qt 依赖。

    Args:
        script: 用于命令行提权重启的入口文件路径。

    Returns:
        当前模式的 OK 配置。取消工具选择时返回 None。

    Raises:
        RuntimeError: 子会话与诊断模式或无界面模式冲突。
    """
    os.chdir(script.parent)
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    elif not Path('.git').exists() and not (os.getenv('PYAPPIFY_VERSION') or os.getenv('PYAPPIFY_APP_VERSION')):
        os.environ.setdefault('OK_DISABLE_PYAPPIFY', '1')

    from src.windows import choose, ensure_task_admin, game_config
    child_session = '--child-session' in sys.argv
    if child_session:
        sys.argv.remove('--child-session')
        if '--tools' in sys.argv or os.getenv('OK_SP_GAME_EXE', '').strip():
            raise RuntimeError('--child-session 不能与只读诊断入口同时使用')
        if '-h' in sys.argv or '--headless' in sys.argv:
            raise RuntimeError('--child-session 需要图形界面来显示 Child Session 页并启动子会话 agent')
    if '--tools' in sys.argv:
        sys.argv.remove('--tools')
        config = choose(tools=True)
    elif os.getenv('OK_SP_GAME_EXE', '').strip():
        config = config_from_env()
    else:
        task = '-t' in sys.argv or '--task' in sys.argv or any(
            arg.startswith('--task=') for arg in sys.argv)
        if task and not child_session and sys.platform == 'win32':
            ensure_task_admin(script)
        combat = '--combat' in sys.argv
        if combat:
            sys.argv.remove('--combat')
        activities = '--activities' in sys.argv
        if activities:
            sys.argv.remove('--activities')
        if child_session:
            from src.windows import connect_child_session
            config = connect_child_session()
        elif task:
            from src.launcher import connect_task
            config = connect_task()
        else:
            config = game_config()
        if config:
            register_tasks(config, combat=combat, activities=activities)
    return config


def configure_app(config: dict) -> bool:
    """为当前配置注册全局选项并设置首次运行语言。

    Args:
        config: 传给 OK 的配置，原地更新。

    Returns:
        是否首次运行。必须在 OK 创建基础配置文件之前判断。
    """
    from ok import ConfigOption
    from ok.util.GlobalConfig import basic_options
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
    return not Path(config['config_folder'], basic_options.name + '.json').exists()


def apply_first_run_defaults(app) -> None:
    """仅在首次运行时设置快捷键、窗口大小和快捷方式选项。

    Args:
        app: 已初始化全局配置的 OK 实例。
    """
    from ok.util.GlobalConfig import basic_options, CREATE_DESKTOP_SHORTCUT, CREATE_START_MENU_SHORTCUT

    options = app.global_config.get_config(basic_options)
    options['Start/Stop'] = 'None'
    options['Auto Resize Game Window'] = False
    options[CREATE_DESKTOP_SHORTCUT] = False
    options[CREATE_START_MENU_SHORTCUT] = False
