import os
from pathlib import Path

from src.config import configure_app, startup_config


def create_app(config):
    """创建 OK 实例，保留首次运行与子会话初始化。

    参考 ok-nte@7b768a5 main.py L16–26 和 ok-end-field@cab6e298
    main.py L7–28。SP 保留独立的创建步骤，启动前需准备子会话设备。

    Args:
        config: 所选运行模式的应用配置。

    Returns:
        已完成初始化但尚未启动的 OK 实例。
    """
    from src.windows import install_startup_patches
    install_startup_patches(config)
    configure_app(config)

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
    return app


def main():
    """加载所选模式的配置并启动 OK。"""
    script = Path(__file__).resolve()
    os.chdir(script.parent)
    import pyappify
    if pyappify.is_package_install():
        pyappify.install_portable_launcher()
    elif not Path('.git').exists() and not (os.getenv('PYAPPIFY_VERSION') or os.getenv('PYAPPIFY_APP_VERSION')):
        os.environ.setdefault('OK_DISABLE_PYAPPIFY', '1')

    config = startup_config(script)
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
