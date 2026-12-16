"""用户点一次 TapTap 按钮才调用。仅处理已核对的国服 PC 入口。"""
from pathlib import Path
from src.config import GAME_EXE

TAPTAP_URL = ('taptap://taptap.com/app?app_id=754910&auto_launch=true'
              '&ch_src=desktop---&game_type=pc&platform=pc')


def validate_shortcut(path):
    # 仅借桌面快捷方式确认用户使用该渠道，绝不执行文件中读取到的路径或参数。
    if not path.is_file() or path.stat().st_size > 4096:
        return False
    data = path.read_bytes()
    try:
        text = data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig')
    except UnicodeDecodeError:
        return False
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    sections = [s for s in lines if s.startswith('[')]
    urls = [s for s in lines if s.partition('=')[0].strip().lower() == 'url']
    return (lines[:1] == sections == ['[InternetShortcut]']
            and urls == ['URL=' + TAPTAP_URL])


def request_start(desktop, processes, open_url):
    """只发送一次已核对的协议。已有客户端或启动器则交给窗口轮询。"""
    for proc in processes:
        name = (proc.info.get('name') or '').casefold()
        if name == GAME_EXE.casefold():
            return '检测到游戏进程，请保持游戏窗口可见。'
        if name == 'launcher.exe':
            path = (proc.exe() or '').replace('\\', '/').casefold()
            if not path or path.endswith('/pc games/754910/taptap/launcher.exe'):
                return '已检测到启动器，请确认是否已在启动游戏。'
    if not validate_shortcut(Path(desktop) / '白银之城.url'):
        raise RuntimeError('未找到匹配的白银之城 TapTap 桌面快捷方式，请手动打开游戏并重试连接。')
    if not open_url(TAPTAP_URL):
        raise RuntimeError('TapTap 未接受启动请求，请手动打开游戏并重试连接。')
    return '已向 TapTap 发送启动请求。'
