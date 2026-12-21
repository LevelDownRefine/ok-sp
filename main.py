from pathlib import Path

from src.config import apply_first_run_defaults, configure_app, startup_config


def create_app(config):
    """创建 OK 实例并在启动前准备子会话设备。"""
    from src.windows import install_startup_patches
    install_startup_patches(config)
    first_run = configure_app(config)

    import ok
    app = ok.OK(config)
    if config.get('child_session'):
        from src.child_session_runtime import prepare_device_manager
        prepare_device_manager(app.device_manager)
    if first_run:
        apply_first_run_defaults(app)
    return app


def main():
    config = startup_config(Path(__file__).resolve())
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
