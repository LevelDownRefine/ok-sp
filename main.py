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


def main():
    os.chdir(Path(__file__).resolve().parent)
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    from src.windows import choose
    if '--tools' in sys.argv:
        sys.argv.remove('--tools')
        config = choose(tools=True)
    elif os.getenv('OK_SP_GAME_EXE', '').strip():
        config = config_from_env()
    else:
        combat = '--combat' in sys.argv
        if combat:
            sys.argv.remove('--combat')
        activities = '--activities' in sys.argv
        if activities:
            sys.argv.remove('--activities')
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
