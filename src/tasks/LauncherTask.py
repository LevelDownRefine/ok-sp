"""通过官方启动器自动启动白银之城（参考 ok-nte 的 LauncherTask）。

- 不直接拉起裸客户端 exe（缺启动器下发的短时 -Key 会退出）。
- 切截图绑定到启动器窗口，用米黄颜色块定位「开始游戏」按钮并点击（不依赖 OCR/模板）。
- 游戏进程/窗口出现后切回游戏截图绑定。
"""
import os
import time

from ok import BaseTask

from src import launcher_start as ls
from src.config import GAME_EXE


class LauncherTask(BaseTask):
    CONF_LAUNCHER_PATH = '启动器路径'
    CONF_TIMEOUT = '等待秒数'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '启动游戏'
        self.description = ('自动打开官方启动器并点击「开始游戏」。'
                            '无需手动进游戏；不会直接启动裸客户端。')
        self.default_config.update({
            self.CONF_LAUNCHER_PATH: '',
            self.CONF_TIMEOUT: 180,
        })
        self.config_type[self.CONF_TIMEOUT] = {'min': 30, 'max': 600}
        self.visible = True
        # 启动器窗口绑定（动态的，运行时才切）
        self._launcher_capture = {
            'windows': {
                'exe': list(ls.LAUNCHER_EXES),
                'title': ls.LAUNCHER_TITLE,
                'capture_method': ['WGC', 'BitBlt_RenderFull', 'BitBlt'],
                'require_bg': False,
            },
        }
        self._game_capture = {
            'windows': {
                'exe': [GAME_EXE],
                'capture_method': ['WGC', 'BitBlt_RenderFull', 'BitBlt'],
                'require_bg': False,
            },
        }

    # ---------- 进程 / 窗口 ----------
    def _find_proc(self, names):
        import psutil  # 延迟导入，保持模块可跨平台加载
        wanted = {str(n).lower() for n in (names if isinstance(names, (list, tuple, set)) else [names])}
        found = []
        for proc in psutil.process_iter(['pid', 'name']):
            try:
                if (proc.info.get('name') or '').lower() in wanted:
                    found.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return found

    def _launcher_running(self):
        return bool(self._find_proc(ls.LAUNCHER_EXES))

    def _game_running(self):
        return bool(self._find_proc(GAME_EXE))

    def _start_launcher(self):
        configured = (self.config.get(self.CONF_LAUNCHER_PATH) or '').strip()
        path = ls.launcher_exe_path(configured)
        if not path:
            self.log_error('未找到官方启动器，请在任务设置里填写启动器路径（Launcher.exe）。')
            return False
        if path != configured:
            # 与 ok-nte 一致：解析出的路径写回配置，下次直接用。
            self.config[self.CONF_LAUNCHER_PATH] = path
            self.log_info(f'记录启动器路径: {path}')
        try:
            self.log_info(f'启动官方启动器: {path}')
            os.startfile(path)
        except Exception as e:
            self.log_error(f'启动启动器失败: {e}')
            return False
        return True

    def _wait(self, predicate, timeout, label, interval=1.0):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            if predicate():
                return True
            self.sleep(interval)
        self.log_warning(f'等待{label}超时（{timeout} 秒）')
        return False

    # ---------- 截图绑定切换 ----------
    def _switch_capture(self, config, label):
        try:
            self.executor.device_manager.ensure_capture(config)
            self.log_info(f'截图已切到{label}')
            return True
        except Exception as e:
            self.log_warning(f'切换{label}截图失败: {e}')
            return False

    # ---------- 找「开始游戏」按钮 ----------
    def _find_start_button(self):
        """用米黄颜色块定位（抗缩放/改版）。返回可点击的 Box。"""
        from ok.feature.Box import Box
        frame = self.next_frame()
        if frame is None:
            return None
        # 主判据：右下区域最大的米黄色连通块
        hit = ls.find_start_button_by_color(frame)
        if hit:
            cx, cy, area, conf, box = hit
            self.log_info(f'颜色找到「开始游戏」: 中心=({cx:.0f},{cy:.0f}) 面积={area}')
            return Box(cx, cy, 2, 2, confidence=conf, name='开始游戏')
        return None

    def _click_start(self, timeout):
        self.log_info(f'等待启动器「开始游戏」按钮，最多 {timeout} 秒')
        start = time.monotonic()
        last_log = 0
        while time.monotonic() - start < timeout:
            if self._game_running():
                self.log_info('游戏进程已出现，视为启动成功')
                return True
            btn = self._find_start_button()
            if btn:
                ls.click_start_button(self, btn)
                self.log_info('已点击「开始游戏」')
                return True
            if time.monotonic() - last_log > 10:
                self.log_info('尚未识别到「开始游戏」按钮，继续等待…')
                last_log = time.monotonic()
            self.sleep(1)
        return False

    def _ensure_launcher_window(self):
        hits = ls.find_launcher_window(self)
        if not hits:
            self.log_warning('未找到启动器主窗口，等待其出现')
            return False
        hwnd, size = hits[0]
        self.log_info(f'启动器窗口 hwnd={hwnd}, size={size}')
        return ls.ensure_window_visible(hwnd, self)
    # ---------- 主流程 ----------

    def run(self):
        timeout = int(self.config.get(self.CONF_TIMEOUT, 180))
        if self._game_running():
            self.log_info('游戏已在运行，切换到游戏截图绑定即可')
            self._switch_capture(self._game_capture, '游戏')
            return
        if not self._launcher_running() and not self._start_launcher():
            return
        if not self._wait(self._launcher_running, timeout, '启动器窗口', interval=2):
            return
        # 启动器从引导器到主窗口需要几秒：轮询等窗口真正就绪（含恢复最小化）。
        if not self._wait(self._ensure_launcher_window, 30, '启动器主窗口', interval=1):
            self.log_error('启动器窗口始终未就绪，无法继续。')
            return
        # 窗口刚恢复时截图绑定可能仍失败，重试几次
        if not self._wait(lambda: self._switch_capture(self._launcher_capture, '启动器'), 20, '启动器截图绑定', interval=1):
            self.log_error('无法绑定启动器窗口截图，退出。')
            return
        try:
            if not self._click_start(timeout):
                self.log_error('未能在启动器上点击「开始游戏」，请手动点击后重试。')
                return
            # 等游戏进程和窗口
            if not self._wait(self._game_running, timeout, '游戏进程', interval=2):
                self.log_error('点击后游戏进程未出现。')
                return
        finally:
            # 无论成功与否，尽量把截图切回游戏窗口
            self._wait(self._game_running, 30, '游戏进程(收尾)', interval=1)
            self._switch_capture(self._game_capture, '游戏')
