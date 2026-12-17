"""仅在源码目录显式启动本机开发服务。常规 EXE 和 GUI 不导入此文件。"""
import argparse
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description='启动 ok-sp 的本机 ok-script MCP 服务')
    parser.add_argument('--port', type=int, default=0, help='默认由系统分配本机空闲端口')
    options = parser.parse_args()
    if not 0 <= options.port <= 65535:
        parser.error('端口须在 0 至 65535 之间')

    root = Path(__file__).resolve().parents[1]
    if not (root / '.git').exists():
        parser.error('请从 ok-sp 的 Git 源码目录启动，安装包不提供这个开发入口')
    os.chdir(root)
    sys.path.insert(0, str(root))
    os.environ['OK_DISABLE_PYAPPIFY'] = '1'

    # 子进程可能继承终端的“忽略 Ctrl+C”标志。只恢复当前开发进程的响应。
    import win32api
    import win32console
    if win32console.GetConsoleWindow():
        win32api.SetConsoleCtrlHandler(None, False)

    from main import create_app, register_tasks
    from src.windows import connect_game
    from ok.ui.qt.common.config import cfg

    # 只绑定已经打开的唯一客户端，保留原生截图、焦点和输入检查。
    config = connect_game()
    register_tasks(config)
    config['gui'] = None
    config['config_folder'] = 'configs/mcp-dev'
    cfg.path = str(root / config['config_folder'] / 'ui_config.json')
    config['mcp'] = {'enabled': True, 'port': options.port}
    runtime = create_app(config)
    try:
        runtime.start_mcp_server()
        # 3.0.26 的无界面 start() 在主线程无限期 join，Windows Python 3.12
        # 可能一直无法处理 Ctrl+C。直接在主线程使用同一等待逻辑，不启动任务。
        runtime.wait_task()
    finally:
        try:
            runtime.stop_mcp_server()
        finally:
            runtime.quit()


if __name__ == '__main__':
    main()
