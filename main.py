import multiprocessing
import os
import sys
from pathlib import Path

from src.app import create_app, startup_config


def main():
    """初始化运行目录并启动 OK 应用。

    参考 BnanZ0/ok-nte@7b768a5 main.py 的 main（L1–26）。
    SP 从源码运行时也切换工作目录，保证相对资源路径有效。
    """
    multiprocessing.freeze_support()
    script = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve()
    os.chdir(script.parent)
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
