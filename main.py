import os
import sys
from pathlib import Path

from src.config import config_from_env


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


def register_tasks(config, *, combat=False, activities=False):
    tasks = config['onetime_tasks']
    if not any(item[1] == 'GameEstateTask' for item in tasks):
        return
    launcher = [t for t in tasks if t[1] == 'LauncherTask']
    if combat:
        config['onetime_tasks'] = launcher + [['src.tasks.CombatTask', 'CombatTask']]
        return
    if activities:
        tasks.clear()
        tasks.extend(launcher)
    # 入口不依赖目录扫描。各任务运行时仍由 OK 校验必需的模板。
    for name in ('CoffeeTask', 'VineTask', 'RidingTask'):
        tasks.append(['src.tasks.ActivityTask', name])
    if not activities:
        tasks.append(['src.tasks.CombatTask', 'CombatTask'])
        tasks.append(['src.tasks.TrainingTask', 'TrainingTask'])
        tasks.append(['src.tasks.HotelTask', 'HotelTask'])


def main():
    os.chdir(Path(__file__).resolve().parent)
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
    elif '-t' in sys.argv or '--task' in sys.argv:
        # 命令行指定任务时跳过等待游戏窗口的 GUI（游戏可能还没启动）。
        # 保留 sys.argv 里的 -t，交给 OK 框架解析并自动执行对应任务。
        from src.config import GAME_EXE, GAME_CLASS, build_config
        config = build_config(GAME_EXE, GAME_CLASS)
        register_tasks(config)
    elif os.getenv('OK_SP_GAME_EXE', '').strip():
        config = config_from_env()
    else:
        combat = '--combat' in sys.argv
        if combat:
            sys.argv.remove('--combat')
        activities = '--activities' in sys.argv
        if activities:
            sys.argv.remove('--activities')
        if child_session:
            from src.windows import connect_child_session
            config = connect_child_session()
        else:
            config = choose()
        if config:
            register_tasks(config, combat=combat, activities=activities)
    if config:
        create_app(config).start()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import ctypes
        import traceback
        Path('logs').mkdir(exist_ok=True)
        Path('logs/startup.log').write_text(traceback.format_exc(), encoding='utf-8')
        ctypes.windll.user32.MessageBoxW(0, f'{exc}\n详情见 logs/startup.log', 'ok-sp 启动失败', 16)
        raise
