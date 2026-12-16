# 一键自动日常（第一阶段）

`一键日常` 是 OK 原生手动任务页的新入口，使用现有 `BaseTask`、WGC、截图、OCR、`FeatureSet`、日志和结果窗。它不是第二套任务队列、截图或键鼠系统。

**当前边界：** 第一阶段只把已有实机证据的**城市地产导航与普通收益**接入统一入口。亮里程碑领取尚未实机验证，统一入口会锁定；单栏多 1 容差仅保留在原独立地产任务中，不在统一入口开放。签到、城中漫游/足迹、邮件、历练的识别逻辑保留在原有只读任务中；它们在统一入口中明确显示 `not_implemented`，不会发送输入、不会伪装成自动完成。

**游戏授权：** 自动输入仅限运营方明确允许且符合框架许可的服务器/操作。国际服公平运营声明禁止第三方自动化和模拟输入；未确认授权时不要勾选「自动执行授权」。默认关闭授权，关闭时任务不取帧、不发送任何输入。

## 使用

1. 启动并自动连接唯一游戏窗口，停在稳定主界面（HOME）。当前统一入口要求确认 HOME 后才开始。
2. 在「任务 → 手动」选择「一键日常」，按需勾选模块。
3. 只有在确认服务器规则允许且已有实机验证范围覆盖时才勾选「自动执行授权」；点击「运行任务」。
4. 查看结果窗和 `reports/daily/YYYY-MM-DD-<run_id>.json`（可在配置中关闭保存）。报告不包含邮件正文、原始 OCR 或截图。

保留的原有入口：自动地产（独立窗口/游戏窗口）、城市地产（只读核验）、城市地产自动、日常页面检查、日常巡检、一键日常巡检（只读）、活动签到、邮件、历练、截图预览和 OCR。它们不改名、不删除。`OK_SP_GAME_EXE` 只读诊断模式会从注册列表移除实机地产和统一自动入口。

## 执行结构

```text
DailyUnifiedTask (OK BaseTask)
  └─ DailyOrchestrator
       ├─ 授权检查（默认 False，未授权直接停止）
       ├─ ActionJournal pending 检查（含旧 estate-pending.txt）
       ├─ WindowLeaseManager 非阻塞单飞租约
       ├─ EstateModule
       │    ├─ 稳定 HOME 确认
       │    ├─ run_estate_cycle（从 AutoEstateTask 提取的共享循环）
       │    ├─ EstateRun / EstateSession（未重写）
       │    └─ ActionGateway → LiveInput.send（唯一输入提交点）
       ├─ UnavailableModule（签到/漫游/邮件/历练，状态 not_implemented）
       └─ DailyReport → JSON + Observation → Preview/Overview
```

- `ActionGateway` 在每次动作前检查租约、pending、当前页面、任务停止/禁用状态和调用方的新鲜帧/唯一目标确认；不重试。实机 Esc 也在派发前重新确认页面。
- 新鲜帧检查复用 OK 3.0.26 `TaskExecutor.next_frame()` 写入的 `_last_frame_time`（`get_frame()` 返回画面后立即记录）；相同或倒退的捕获时间一律视为旧帧。升级 ok-script 时需复核该接口。结果不明时保留 pending，停止后续自动输入。
- 全局截止时间传入 `ActionGateway` 并由地产共享循环检查；OCR 后和实际派发前都会检查取消、禁用与退出状态，框架停止异常原样传播。
- 地产完成/跳过/失败后，只有确认返回 HOME 才允许继续下一个自动模块。
- 统一入口与实机地产在创建输入实例前检查 pending；历史遗留的 `configs/estate-pending.txt` / `configs/daily-pending.json` 不会自动清除，发现时拒绝新的自动输入；本次已确认到账的 pending 仍由原 `LiveInput`/本地回放正常清除。独立回放窗口使用独立 journal，不受真实游戏 pending 影响。
- 报告区分 `completed`、`partial`、`unconfirmed`、`skipped_cooldown`、`skipped_no_work`、`uncertain`、`not_returned`，基线不完整或只完成部分奖励不会报告正常完成。
- 只读诊断入口继续使用原有 `Observation`/`Overview`、`DailyRound` 和邮件四裁区隐私边界。

## 第一阶段验证

离线单命令：

```powershell
python -B -m unittest discover -s tests -v
```

2026-12-16 本轮离线环境结果：104 项测试，通过 103，跳过 1（可选 Tesseract 固定图），失败 0。新增测试覆盖未授权零输入、单飞租约、pending 阻止输入及旧文件不自动清除、相同捕获时间/不同对象重复帧拒绝、实机 Esc 前页面变化、OCR 期间取消与新增 pending、动作超时、全局超时传入模块、普通失败隔离、模块间 pending、结果不明/未返回停止后续、真实 `EstateRun` + 假 driver/帧完整共享循环、原版/共享循环 live=False 与 live=True 等价性、未验证里程碑锁定、里程碑未知导致部分完成、基线不完整分类、独立回放 pending 隔离。

**未完成/未验证：**

- 城中漫游/足迹、活动签到、邮件附件、历练的自动导航、操作、核验、返回尚未实现；当前只提供协议占位和 `not_implemented` 报告。
- 本轮未运行真实游戏输入、真实 Windows WGC/OCR 或实机到账验证；不要将离线测试当作实机验收。
- 下一步按 `signin → roam/footprint → mail → training` 逐个补齐完整自动闭环，每个模块仍需单独授权、实机样本和回归。
