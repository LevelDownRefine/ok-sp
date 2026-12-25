"""持键生命周期与非阻塞停止检查，供各任务复用。"""
from contextlib import ExitStack, contextmanager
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


def input_check(interaction, lease):
    """绑定当前任务，派发前复核执行线程、窗口租约和会话。"""
    from ok import og
    from src.daily_flow.actions import refused

    executor = og.executor
    task = executor.current_task

    def check():
        lease.assert_valid()
        if (task is None or not executor.is_executor_thread() or executor.current_task is not task
                or executor.interaction is not interaction):
            raise refused('任务或会话已切换，停止输入')
        check_key_runtime(task)

    check()
    return check


@contextmanager
def input_guard(interaction):
    from src.daily_flow.actions import acquire_window_lease

    with acquire_window_lease() as lease:
        yield input_check(interaction, lease)
