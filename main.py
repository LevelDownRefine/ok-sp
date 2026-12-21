import multiprocessing
import os
import sys
from pathlib import Path

from src.config import startup_config


def main():
    """初始化运行目录并启动 OK 应用。

    参考 BnanZ0/ok-nte@7b768a5 main.py 的 main（L1–26）。
    SP 从源码运行时也切换工作目录，保证相对资源路径有效。
    """
    multiprocessing.freeze_support()
    script = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve()
    os.chdir(script.parent)
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    elif not Path('.git').exists() and not (os.getenv('PYAPPIFY_VERSION') or os.getenv('PYAPPIFY_APP_VERSION')):
        os.environ.setdefault('OK_DISABLE_PYAPPIFY', '1')

    config = startup_config(script)
    if not config:
        return

    import ok
    from ok.util.GlobalConfig import basic_options, CREATE_DESKTOP_SHORTCUT, CREATE_START_MENU_SHORTCUT

    first = not Path(config['config_folder'], basic_options.name + '.json').exists()
    app = ok.OK(config)
    if config.get('child_session'):
        from src.child_session_runtime import prepare_device_manager
        prepare_device_manager(app.device_manager)
    if first:
        options = app.global_config.get_config(basic_options)
        options['Start/Stop'] = 'None'
        options['Auto Resize Game Window'] = False
        options[CREATE_DESKTOP_SHORTCUT] = False
        options[CREATE_START_MENU_SHORTCUT] = False
    app.start()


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
