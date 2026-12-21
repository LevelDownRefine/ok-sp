import os
import sys
from pathlib import Path

from src.config import config_from_env, register_tasks


def create_app(config):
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
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    from src.windows import choose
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
            from src.windows import ensure_task_admin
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
            from src.windows import launcher_config
            config = launcher_config()
        else:
            config = choose()
        if config:
            register_tasks(config, launcher=task and not child_session,
                           combat=combat, activities=activities)
    return config
