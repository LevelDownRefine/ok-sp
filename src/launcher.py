"""普通桌面 GUI 和命令行共用的标题页登录。"""
import time

from src import game_start


def _global_title_point(boxes):
    """按简中标题和侧栏识别。区服栏只核对布局，不匹配区服名称。"""
    from src.child_session_runtime import TITLE_ENTRY_CENTER
    labels = set()
    server_labels = 0
    prompts = []
    for b in boxes:
        name = ''.join(b.name.split())
        x, y = b.x + b.width / 2, b.y + b.height / 2
        if 1800 < x < 1910 and 210 < y < 620 and name in ('公告', '设置', '登出', '修复'):
            labels.add(name)
        elif (860 < x < 1060 and 850 < y < 920 and 0 < b.width <= 360 and 0 < b.height <= 50):
            server_labels += 1
        elif 820 < x < 1100 and 400 < y < 560 and name == '白银之城':
            labels.add(name)
        elif name.upper() == 'CLICKTOSTART':
            prompts.append(b)
        elif b.x < 1650 and b.x + b.width > 270 and b.y < 975 and b.y + b.height > 140:
            return None
    if server_labels > 1 or len(labels) != 5:
        return None
    if prompts:
        # 区服条在提示下方；国内标题判定会把它当弹窗，独立检查提示范围。
        if len(prompts) != 1:
            return None
        b = prompts[0]
        if (b.confidence >= .9 and b.x >= 640 and b.x + b.width <= 1280
                and 580 < b.y and b.y + b.height < 840 and b.width >= 100 and b.height >= 12):
            return b.center()
        return None
    # 提示未出现时，仍需看到唯一的区服栏，避免把加载过程当作可唤醒的标题。
    return TITLE_ENTRY_CENTER if server_labels else None


def enter_game(interaction, task, *, already_running):
    from src.child_session_runtime import (
        TITLE_ENTRY_CENTER,
        TITLE_LOAD_TIMEOUT,
        _task_start_page,
        _title_entry_snapshot,
    )

    from src.daily_flow.frame_gate import FrameGate
    from src.daily_flow.window_retry import (
        INTERRUPTIONS,
        WindowTemporarilyBlocked,
        wait_until_ready,
    )

    driver = interaction.foreground_input()
    international = game_start._global_install(getattr(getattr(driver, 'identity', None), 'path', None))

    def title_target(frame):
        if international:
            from src.child_session_runtime import _title_screen
            state, boxes = _title_screen(frame, task)
            return _global_title_point(boxes) if state == 'other' else None
        return TITLE_ENTRY_CENTER if _title_entry_snapshot(frame, task) else None

    deadline = time.monotonic() + TITLE_LOAD_TIMEOUT
    gate = FrameGate()
    attempts = retry_at = 0
    previous = None

    def check_page():
        nonlocal already_running, previous, attempts, retry_at
        # wait_until 已在 pre_action 核验窗口后取帧。
        frame = gate.accept(task.frame, task.executor, client_size=driver.size)
        point = title_target(frame) if already_running else None
        if already_running and not point:
            return True
        already_running = False
        page = _task_start_page(frame, task)
        if page and page == previous:
            driver.check()
            task.log_info(f"已确认游戏页面 {page}")
            return True
        previous = page
        if page or attempts >= 2 or time.monotonic() < retry_at:
            return False
        point = point or title_target(frame)
        if point and click_title(point):
            attempts += 1
            retry_at = time.monotonic() + 10
            task.log_info(f"已发送第 {attempts} 次进入点击，等待大世界或主菜单")
        return False

    def click_title(point):
        class TitleChanged(Exception):
            """国际服标题特效可能短暂遮住提示。"""

        def matches():
            driver.check()
            frame = gate.accept(task.next_frame(), task.executor, client_size=driver.size)
            current = title_target(frame)
            return current and max(abs(a - b) for a, b in zip(current, point)) <= 8

        def guard():
            if not matches():
                if international:
                    raise TitleChanged
                raise RuntimeError("登录画面已变化，取消点击")

        task.log_info("识别到标题页，等待 3 秒复核")
        task.sleep(3)
        if not matches():
            return False
        try:
            driver.click_client("title_entry", point, guard)
        except TitleChanged:
            return False
        except WindowTemporarilyBlocked:
            task.log_info("进入点击前失焦或被遮挡，未发出点击")
            raise
        return True

    def still_bound():
        # 失焦本身由 window_ready 报告；这里只让 F10、用户接管、窗口身份变化抛出。
        try:
            driver.check()
        except WindowTemporarilyBlocked:
            pass

    try:
        # 恢复后只重启框架等待，不重置登录时限及点击次数。
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                if task.wait_until(check_page, time_out=remaining, settle_time=0,
                                   pre_action=driver.check, post_action=lambda: task.sleep(1)):
                    return
                break
            except WindowTemporarilyBlocked:
                task.log_info("登录期间暂时失焦，等待原游戏窗口恢复")
                previous = None
                from src.estate_live import window_ready
                if not wait_until_ready(window_ready, check=still_bound, sleep=task.sleep,
                                        clock=time.monotonic, timeout=max(deadline - time.monotonic(), 0)):
                    break
        if not attempts:
            raise RuntimeError(
                "未确认大世界或主菜单，且未发送进入点击，请检查游戏窗口是否在前台及登录状态"
            )
        raise RuntimeError("未确认大世界或主菜单，请检查登录或加载状态")
    finally:
        # 本函数的失焦记录不留给后续任务；硬停止记录保留。
        INTERRUPTIONS.blocked = None
        INTERRUPTIONS.blocked_point = None
        monitors = driver.hwnd_window.visible_monitors
        if driver in monitors:
            monitors.remove(driver)
