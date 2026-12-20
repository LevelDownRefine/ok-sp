from unittest import TestCase
from src.daily_flow.modules.detective import TRACK, TASKS, verified
from src.daily_flow.modules.pc_ui import page
from src.daily_flow.modules.reward_ui import Target


def snap(kind, state, level, xp, weekly):
    ready = state == 'ready'
    targets = (Target(kind + '_claim', (1404, 989)),) if ready else ()
    return page(kind, targets, (state, level, xp, weekly, ready and kind == TRACK, ready and kind == TASKS))


class DetectiveTests(TestCase):
    def test_weekly_receipt_requires_same_page_and_exact_growth(self):
        before = snap(TASKS, 'ready', 15, 400, 6400)
        self.assertTrue(verified(before, snap(TASKS, 'done', 16, 200, 7200)))
        self.assertTrue(verified(before, snap(TASKS, 'done', 15, 700, 6700)))
        for after in (snap(TRACK, 'ready', 16, 200, 7200), snap(TASKS, 'done', 15, 400, 6400),
                      snap(TASKS, 'done', 16, 200, 7100), snap(TASKS, 'ready', 16, 200, 7200),
                      snap(TASKS, 'unknown', 16, 200, 7200), snap(TASKS, 'done', 14, 400, 5400)):
            self.assertFalse(verified(before, after))

    def test_track_receipt_requires_unchanged_level_and_experience(self):
        before = snap(TRACK, 'ready', 16, 200, 7200)
        self.assertTrue(verified(before, snap(TRACK, 'done', 16, 200, 7200)))
        for after in (snap(TRACK, 'done', 15, 400, 6400), snap(TASKS, 'done', 16, 200, 7200),
                      snap(TRACK, 'unknown', 16, 200, 7200), snap(TRACK, 'ready', 16, 200, 7200)):
            self.assertFalse(verified(before, after))


    def test_distinct_native_button_receipt_accepts_capped_or_unknown_xp(self):
        for kind in (TASKS,TRACK):
            for xp in ((17,200,12000),(None,None,None)):
                before = page(kind,(Target(kind+'_claim',(1404,989)),),('ready',*xp,False,False,'active_bulk'))
                after = page(kind,payload=('done',*xp,False,False,'inactive_bulk'))
                self.assertTrue(verified(before,after))
                self.assertFalse(verified(before,page(kind,payload=('done',*xp,False,False,'unknown'))))
                other = TRACK if kind==TASKS else TASKS
                self.assertFalse(verified(before,page(other,payload=after.payload)))


# ---- #80：分阶段停止摘要与有限复核。仅合成页面序列，不含游戏画面。 ----
from itertools import cycle
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.daily_flow.actions import ActionGateway, WindowLeaseManager
from src.daily_flow.contracts import EvidenceLevel, ModuleResult, ModuleStatus
from src.daily_flow.frame_gate import FrameGate
from src.daily_flow.journal import ActionJournal
from src.daily_flow.orchestrator import DailyOrchestrator
from src.daily_flow.window_retry import INTERRUPTIONS, blocked, hard_stop
from src.daily_flow.modules.detective import DetectiveModule
from src.daily_flow.modules.reward_ui import CLOSE, ESC, HOME, MENU, OVERLAY, PC, Profile, Snapshot

try:
    import numpy as np
except ImportError:
    np = None

U = Snapshot()               # 未识别页面
DUP = object()               # 复用上一帧对象（缓存）
STALE = object()             # 新对象，捕获时间不前进
FOCUS = object()             # 读取时窗口失焦
TAKEOVER = object()          # 读取时检测到用户按键


def pass_page(kind, ready):
    other = TASKS if kind == TRACK else TRACK
    targets = (Target(other + '_tab', (797, 64) if other == TRACK else (888, 64)),)
    if ready:
        targets += (Target(kind + '_claim', (1404, 989)),)
    return page(kind, targets, ('ready' if ready else 'done', 17, 200, 12000, False, False,
                                'active_bulk' if ready else 'inactive_bulk'))


HOME_VIEW = page(HOME)
MENU_VIEW = page(MENU, (Target('pass_entry', (1466, 460)),))
TASKS_READY, TASKS_DONE = pass_page(TASKS, True), pass_page(TASKS, False)
TRACK_READY, TRACK_DONE = pass_page(TRACK, True), pass_page(TRACK, False)
OVERLAY_VIEW = Snapshot(OVERLAY, (Target(CLOSE, (960, 910)),))


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Screens:
    """每次输入后切换到下一段；段内按读取顺序给出页面，列表末项重复，cycle 无限交替。"""

    def __init__(self, clock, phases):
        self.clock, self.phases = clock, iter(phases)
        self.view = None
        self.source = None
        self.advance()
        self.gate = FrameGate()
        self.executor = SimpleNamespace(_last_frame_time=0)
        self.frame = None
        self.reads = 0

    def advance(self):
        phase = next(self.phases, None)
        if phase is not None:
            self.source = phase if isinstance(phase, cycle) else self._repeat(list(phase))

    @staticmethod
    def _repeat(items):
        yield from items
        while True:
            yield items[-1]

    def __call__(self):
        """遵守 FrameGate：每帧经真实 accept，重复对象或时间不前进即拒绝。"""
        item = next(self.source)
        self.reads += 1
        if item is FOCUS:
            raise blocked('所选窗口不在前台，已停止输入。')
        if item is TAKEOVER:
            raise hard_stop('检测到按键或鼠标按下，停止输入。')
        if item is DUP:
            frame = self.frame
        else:
            frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        if item is not STALE:  # 缓存帧沿用上次捕获时间，与 OK executor 一致
            self.clock.now += .01
            self.executor._last_frame_time = self.clock.now
        self.gate.accept(frame, self.executor)
        self.frame = frame
        if item in (DUP, STALE):
            return self.view
        self.view = item
        return item


class Driver:
    """遵守 NativeRewardDriver 约定：同帧唯一目标，Esc 无坐标，其余须有坐标。"""
    pending = None

    def __init__(self, screens):
        self.screens, self.sent, self.broken = screens, [], set()

    def send(self, action, boxes):
        if action in self.broken:
            self.sent.append(action)
            raise OSError('输入驱动异常')
        matches = [t for t in boxes if isinstance(t, Target) and t.key == action]
        if len(matches) != 1:
            raise RuntimeError('目标不唯一')
        if (action == ESC) != (matches[0].point is None):
            raise RuntimeError('非法目标')
        self.sent.append(action)
        self.screens.advance()


class StageHarness(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.journal = ActionJournal(root / 'action.json', root / 'estate.txt')
        self.clock = Clock()
        self.info = []
        self.task = SimpleNamespace(info_set=lambda *a: self.info.append(a), sleep=self.sleep)
        self.gateway = ActionGateway(self.task, self.journal)
        self.gateway.clock = self.clock
        INTERRUPTIONS.clear()
        self.addCleanup(INTERRUPTIONS.clear)

    def sleep(self, seconds):
        self.clock.now += seconds

    def run_flow(self, *phases, module=None, broken=()):
        self.screens = Screens(self.clock, phases)
        self.driver = Driver(self.screens)
        self.driver.broken.update(broken)
        with WindowLeaseManager().acquire() as lease:
            return (module or DetectiveModule(Profile(execution_scope=PC))).execute(
                self.task, lease, self.gateway, self.driver, self.screens)

    def assertStopped(self, result, *parts):
        for part in parts:
            self.assertIn(part, result.note)
        self.assertNotIn('未取得连续一致的页面证据', result.note)


@unittest.skipUnless(np is not None, 'NumPy required for FrameGate frames')
class DetectiveStageTests(StageHarness):

    # 暂时未知后恢复
    def test_brief_unknown_in_each_stage_recovers_and_continues(self):
        result = self.run_flow([HOME_VIEW], [MENU_VIEW], [U, U, U, TASKS_DONE], [U, U, TRACK_DONE],
                               [U, U, HOME_VIEW])
        self.assertEqual(self.driver.sent, [ESC, 'pass_entry', 'pass_track_tab', ESC])
        self.assertEqual(result.status, ModuleStatus.SKIPPED_NO_WORK)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    def test_brief_unknown_after_claim_still_verifies_once(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY], [U, U, U, TASKS_DONE], [U, TRACK_READY],
                               [U, OVERLAY_VIEW], [U, TRACK_DONE], [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim', 'pass_track_tab',
                                            'pass_track_claim', CLOSE, ESC])
        self.assertEqual(result.status, ModuleStatus.COMPLETED)
        self.assertEqual(result.verified_actions, 2)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())

    # 已领状态
    def test_already_claimed_sends_no_claim(self):
        result = self.run_flow([MENU_VIEW], [TASKS_DONE], [TRACK_DONE], [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab', ESC])
        self.assertEqual(result.status, ModuleStatus.SKIPPED_NO_WORK)
        self.assertEqual(result.verified_actions, 0)

    # 交替抖动
    def test_alternating_switch_stops_with_stage_summary_and_no_esc(self):
        result = self.run_flow([HOME_VIEW], [MENU_VIEW], [TASKS_DONE], cycle([TRACK_DONE, U]))
        self.assertEqual(self.driver.sent, [ESC, 'pass_entry', 'pass_track_tab'])
        self.assertEqual(result.status, ModuleStatus.FAILED)
        self.assertFalse(result.returned_home)
        self.assertStopped(result, '切页阶段停止', '预期页面闪现但未连续两帧一致', '最后确认页：纪事页',
                           '预期：等待切换到行录页', '独立新帧复核 52/52 次', '未发出领取', '本项已停止')

    def test_alternating_claim_state_never_claims(self):
        result = self.run_flow([MENU_VIEW], cycle([TASKS_READY, TASKS_DONE]))
        self.assertEqual(self.driver.sent, ['pass_entry'])
        self.assertFalse(self.journal.has_pending())
        self.assertStopped(result, '入口阶段停止', '最后确认页：主菜单', '预期：等待进入侦探行令',
                           '未发出领取')

    # 持续未知
    def test_persistent_unknown_entry_reports_page_step_and_count(self):
        result = self.run_flow([HOME_VIEW], [MENU_VIEW], [U])
        self.assertEqual(self.driver.sent, [ESC, 'pass_entry'])
        self.assertEqual(result.status, ModuleStatus.FAILED)
        self.assertFalse(result.returned_home)
        self.assertStopped(result, '入口阶段停止：持续未识别页面', '最后确认页：主菜单',
                           '预期：等待进入侦探行令', '独立新帧复核 52/52 次', '未发出领取')

    def test_persistent_unknown_before_any_page_is_entry_stage(self):
        result = self.run_flow([U])
        self.assertEqual(self.driver.sent, [])
        self.assertStopped(result, '入口阶段停止：持续未识别页面', '最后确认页：尚未确认',
                           '预期：等待主界面或主菜单', '独立新帧复核 36/36 次')

    def test_wrong_page_confirmed_home_allows_next_without_esc(self):
        result = self.run_flow([HOME_VIEW], [MENU_VIEW], [HOME_VIEW])
        self.assertEqual(self.driver.sent, [ESC, 'pass_entry'])
        self.assertTrue(result.returned_home)
        self.assertStopped(result, '入口阶段停止：页面已识别但不是预期页面', '已回主界面，可继续下一项')

    def test_return_stage_failure_names_return_step(self):
        result = self.run_flow([MENU_VIEW], [TASKS_DONE], [TRACK_DONE], [U])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab', ESC])
        self.assertFalse(result.returned_home)
        self.assertStopped(result, '返回阶段停止：持续未识别页面', '最后确认页：行录页',
                           '预期：等待回到主界面或主菜单')

    def test_return_via_menu_failure_stays_return_stage(self):
        result = self.run_flow([MENU_VIEW], [TASKS_DONE], [TRACK_DONE], [MENU_VIEW], [U])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab', ESC, ESC])
        self.assertStopped(result, '返回阶段停止：持续未识别页面', '最后确认页：主菜单',
                           '预期：等待回到主界面或主菜单')

    def test_failure_after_verified_claim_reports_claim_count(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY], [TASKS_DONE], [U])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim', 'pass_track_tab'])
        self.assertEqual(result.status, ModuleStatus.PARTIAL)
        self.assertFalse(self.journal.has_pending())
        self.assertStopped(result, '切页阶段停止：持续未识别页面', '最后确认页：纪事页',
                           '已发出领取 1 次，已核验 1 次')

    # 可领取后结果不明
    def test_unknown_after_claim_keeps_pending_and_never_resends(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY], [U])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertFalse(result.returned_home)
        self.assertTrue(self.journal.has_pending())
        self.assertStopped(result, '领取后复核阶段停止：持续未识别页面', '最后确认页：纪事页',
                           '预期：领取后等待奖励弹层或按钮变灰', '独立新帧复核 44/44 次',
                           '已发出领取，结果未核验，保留待核验记录', '领取结果不明，未重试')
        again = self.run_flow([TASKS_READY])
        self.assertEqual(self.driver.sent, [])
        self.assertEqual(again.status, ModuleStatus.UNCERTAIN)

    def test_claim_still_ready_after_close_is_uncertain_not_no_reward(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY], [OVERLAY_VIEW], [TASKS_READY])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim', CLOSE])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())
        self.assertStopped(result, '领取后复核阶段停止：页面已识别但不是预期页面',
                           '预期：关闭奖励弹层后等待按钮变灰', '保留待核验记录')

    def test_send_exception_on_claim_is_pending_and_not_retried(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY], [TASKS_DONE], broken={'pass_tasks_claim'})
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim'])
        self.assertEqual(result.status, ModuleStatus.UNCERTAIN)
        self.assertTrue(self.journal.has_pending())
        self.assertStopped(result, '领取后复核阶段停止：取帧、窗口或输入检查中断（OSError）',
                           '已发出领取，结果未核验，保留待核验记录')

    # 单帧闪现
    def test_single_frame_ready_flash_never_claims(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY, TASKS_DONE], [TRACK_DONE], [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab', ESC])
        self.assertEqual(result.status, ModuleStatus.SKIPPED_NO_WORK)
        self.assertFalse(self.journal.has_pending())

    def test_pre_send_flash_rechecks_then_claims_once(self):
        result = self.run_flow([MENU_VIEW], [TASKS_READY, TASKS_READY, TASKS_DONE, TASKS_READY],
                               [TASKS_DONE], [TRACK_DONE], [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim', 'pass_track_tab', ESC])
        self.assertEqual(result.status, ModuleStatus.COMPLETED)
        self.assertFalse(self.journal.has_pending())

    def test_pre_send_mismatch_over_limit_sends_nothing_then_returns(self):
        flicker = [TASKS_READY, TASKS_READY, TASKS_DONE] * 3 + [TASKS_DONE]
        result = self.run_flow([MENU_VIEW], flicker, [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', ESC])
        self.assertEqual(result.status, ModuleStatus.FAILED)
        self.assertTrue(result.returned_home)
        self.assertFalse(self.journal.has_pending())
        self.assertStopped(result, '领取后复核阶段停止：提交前复读与已确认页面不一致 3 次，未发送',
                           '未发出领取', '已回主界面，可继续下一项')

    # 重复缓存
    def test_duplicate_or_stale_frame_never_counts_or_clicks(self):
        for cached in (DUP, STALE):
            with self.subTest(cached='dup' if cached is DUP else 'stale'):
                result = self.run_flow([MENU_VIEW], [TASKS_READY, cached])
                self.assertEqual(self.driver.sent, ['pass_entry'])
                self.assertEqual(result.status, ModuleStatus.FAILED)
                self.assertFalse(self.journal.has_pending())
                self.assertStopped(result, '入口阶段停止：取帧、窗口或输入检查中断（RuntimeError）',
                                   '最后确认页：主菜单', '未发出领取')

    # 总时限
    def test_total_deadline_reports_stage_and_sends_no_esc(self):
        self.gateway.deadline = self.clock() + 3
        result = self.run_flow([HOME_VIEW], [MENU_VIEW], [U])
        self.assertEqual(self.driver.sent, [ESC, 'pass_entry'])
        self.assertEqual(result.status, ModuleStatus.FAILED)
        self.assertStopped(result, '入口阶段停止：总超时', '最后确认页：主菜单', '未发出领取')
        self.assertNotIn('52/52', result.note)

    # 失焦或用户接管
    def test_focus_loss_or_takeover_never_presses_esc(self):
        for marker in (FOCUS, TAKEOVER):
            with self.subTest(focus=marker is FOCUS):
                INTERRUPTIONS.clear()
                result = self.run_flow([MENU_VIEW], [TASKS_DONE], [TRACK_DONE, marker, TRACK_DONE])
                self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab'])
                self.assertFalse(result.returned_home)
                self.assertStopped(result, '切页阶段停止：取帧、窗口或输入检查中断（',
                                   '窗口失焦或用户接管，未按 Esc 返回')

    def test_failure_on_pass_page_returns_with_one_esc_per_page(self):
        result = self.run_flow([MENU_VIEW], [TASKS_DONE], [U] * 52 + [TRACK_DONE], [HOME_VIEW])
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_track_tab', ESC])
        self.assertTrue(result.returned_home)
        self.assertEqual(result.status, ModuleStatus.FAILED)
        self.assertStopped(result, '切页阶段停止：持续未识别页面', '已回主界面，可继续下一项')

    def test_logs_only_stage_text(self):
        self.run_flow([MENU_VIEW], [TASKS_DONE], [TRACK_DONE], [HOME_VIEW])
        stages = [value for key, value in self.info if key == '行令阶段']
        self.assertEqual(stages, ['入口：等待进入侦探行令', '切页：等待切换到行录页',
                                  '返回：等待回到主界面或主菜单'])


class Later:
    module_id, title, config_key, order = 'later', '后续项', '后续项', 60
    evidence_level, supports_menu = EvidenceLevel.PC_TEST, False

    def __init__(self):
        self.ran = 0

    def run(self, task, lease, gateway, **_):
        self.ran += 1
        return ModuleResult(self.module_id, ModuleStatus.COMPLETED, self.title,
                            self.evidence_level, 0, 0, True, '')


@unittest.skipUnless(np is not None, 'NumPy required for FrameGate frames')
class DetectiveOrchestratorTests(StageHarness):
    def run_daily(self, *phases, recover=None):
        detective, later = DetectiveModule(Profile(execution_scope=PC)), Later()
        self.task.recover_daily = recover
        def simulate(module, task, lease, gateway, **_):
            self.screens = Screens(self.clock, phases)
            self.driver = Driver(self.screens)
            return module.execute(task, lease, gateway, self.driver, self.screens)
        with patch('src.daily_flow.modules.reward_cycle.RewardModule.run', simulate):
            report = DailyOrchestrator(self.task, [detective, later], self.gateway,
                                       config={'自动执行授权': True}).run()
        return report, later

    def test_next_module_only_after_confirmed_safe_return(self):
        report, later = self.run_daily([HOME_VIEW], [MENU_VIEW], [HOME_VIEW])
        self.assertEqual(later.ran, 1)
        self.assertFalse(report.pending)
        report, later = self.run_daily([HOME_VIEW], [MENU_VIEW], [U], recover=lambda *_: None)
        self.assertEqual(later.ran, 0)
        self.assertEqual(report.modules[1].status, ModuleStatus.PENDING)

    def test_pending_claim_stops_round_without_recovery(self):
        calls = []
        report, later = self.run_daily([MENU_VIEW], [TASKS_READY], [U],
                                       recover=lambda *a: calls.append(a) or 'home')
        self.assertEqual(later.ran, 0)
        self.assertEqual(calls, [])
        self.assertTrue(report.pending)
        self.assertEqual(self.driver.sent, ['pass_entry', 'pass_tasks_claim'])
