"""离线复现 OK wait_until 的逐帧调用顺序。"""


def install_wait(task):
    def wait_until(condition, *, time_out, settle_time, post_action):
        assert settle_time == 0
        for _ in range(500):
            task.frame = task.next_frame()
            result = condition()
            if result:
                return result
            post_action()
        raise AssertionError('未在回放帧数上限内结束')

    task.wait_until = wait_until
