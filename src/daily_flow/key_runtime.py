"""持键生命周期与非阻塞停止检查，供各任务复用。"""
from contextlib import ExitStack
from time import monotonic, sleep


def hold_keys(controller, keys, seconds, guard, release_when=None):
    # 释放不要求窗口仍在前台。某一键释放异常也要继续释放其余键。
    with ExitStack() as held:
        for key in keys:
            guard()
            control, code = controller(key)
            held.callback(control.release, code)
            control.press(code)
        end = monotonic() + seconds
        while monotonic() < end:
            guard()
            if release_when and release_when():
                break
            sleep(min(.005 if release_when else .025, max(0, end-monotonic())))


def check_key_runtime(task):
    # OK 的 check_enabled() 默认会等暂停结束，持键期间必须使用非阻塞检查。
    executor = task.executor
    event = getattr(executor, 'exit_event', None)
    if event is not None and event.is_set():
        raise RuntimeError('助手正在退出，已停止活动按键')
    if getattr(task, 'paused', False) or getattr(executor, 'paused', False):
        raise RuntimeError('活动已暂停，停止按键')
    executor.check_enabled(check_pause=False)


class SPInteraction:
    """让 OK 任务通过当前会话的受保护驱动短按 Esc。"""

    def send_key(self, key, down_time=0.02):
        """仅支持框架默认短按，实际按压时长沿用 SP 驱动。"""
        from ok import og
        from src.daily_flow.actions import acquire_window_lease, refused

        if key not in ('esc', 'ESC') or down_time != 0.02:
            raise ValueError('仅支持默认时长的 Esc')
        executor = og.executor
        task = executor.current_task
        if task is None or not executor.is_executor_thread() or executor.interaction is not self:
            raise refused('仅允许当前任务在执行线程发送 Esc')

        with acquire_window_lease() as lease:
            check_key_runtime(task)
            driver = self.foreground_input()

            def guard():
                lease.assert_valid()
                if executor.current_task is not task or executor.interaction is not self:
                    raise refused('任务或会话已切换，停止按键')
                check_key_runtime(task)
                driver.check()

            try:
                driver.send_reward_esc(guard)
            finally:
                driver.on_destroy()
                monitors = driver.hwnd_window.visible_monitors
                if driver in monitors:
                    monitors.remove(driver)
