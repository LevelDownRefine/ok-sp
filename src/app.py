import os
import sys
from pathlib import Path

from src.config import config_from_env, register_tasks


def create_app(config):
    """创建应用并应用白银之城的首次运行设置。

    参考 ok-nte@7b768a5 main.py 的 main（L16–26）。子会话设置由 SP 提供。

    Args:
        config: 当前启动模式下的 OK 配置。

    Returns:
        OK: 尚未调用 start 的应用实例。
    """
    from pyappify import is_package_install
    if (not is_package_install() and not Path('.git').exists()
            and not os.getenv('PYAPPIFY_VERSION') and not os.getenv('PYAPPIFY_APP_VERSION')):
        os.environ.setdefault('OK_DISABLE_PYAPPIFY', '1')
    from src.windows import configure
    if config.get('child_session'):
        from src.child_session_runtime import install as install_child_session
        install_child_session()
    from ok import OK, ConfigOption
    from ok.util.GlobalConfig import basic_options, CREATE_DESKTOP_SHORTCUT, CREATE_START_MENU_SHORTCUT
    from ok.ui.qt.common.config import cfg, Language

    configure(config)
    config['global_configs'] = [ConfigOption(
        '高级', default={'红藤重新识别次数': 3, '红藤重试次数': 3, '红藤重试间隔（秒）': 2},
        description='重新识别只读取新画面。补点限于红藤挑战入口和选牌。出牌、弃牌和领奖不重复提交。',
        config_type={'红藤重试次数': {'min': 1, 'max': 5},
                     '红藤重新识别次数': {'min': 1, 'max': 5},
                     '红藤重试间隔（秒）': {'min': 1, 'max': 5}},
    )]
    if not Path(cfg.path).exists():
        cfg.set_language(Language.CHINESE_SIMPLIFIED)
    first = not Path(config['config_folder'], basic_options.name + '.json').exists()
    app = OK(config)
    if config.get('child_session'):
        from src.child_session_runtime import prepare_device_manager
        prepare_device_manager(app.device_manager)
    if first:
        options = app.global_config.get_config(basic_options)
        options['Start/Stop'] = 'None'
        options['Auto Resize Game Window'] = False
        options[CREATE_DESKTOP_SHORTCUT] = False
        options[CREATE_START_MENU_SHORTCUT] = False
    return app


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
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    from ok.util.process import parse_arguments_to_map
    from src.windows import (choose, connect_child_session, ensure_task_admin,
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
        return choose(tools=True)
    if diagnostic:
        return config_from_env()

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
    return config
