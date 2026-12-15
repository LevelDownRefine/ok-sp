# 白银之城日常研究与开发顺序

> 二测归档。现行布局与识别依据见[公测研究和视频定位](launch.md)。

2026-12-13 · ok-sp v0.0.4 · 简中 PC · [视频定位表](frames.md) · [公测验证清单](validation.md)

**先检查城中漫游的可见卡片，再检查历练的当日剩余领奖次数。** 这是目前有连续画面支持、也能仅靠观察提供帮助的两项。地产倒计时可以先用于排除误报。签到、派遣、兑换和周常缺少能独立判定状态的公测画面，暂不提供对应任务。

[官方二测指引](https://silverpalace.leyuansu.com/zh-cn/newsDetail?id=13)给出的二分法测试为 2026-07-23 10:00 至 08-13 10:00（UTC+8），仅 Windows。[公测预下载公告](https://www.taptap.cn/moment/880178663713145952)预告 12 月 14 日 11:00 开服。初版研究在开服前完成。更新版未据此假定公测界面与二测一致。表中「已见」仅指[索引](frames.md)所列测试画面，「公告」指官方计划，「线索」指未核实的说法。「未知」不表示游戏没有该功能。

## 入口、流程与状态

| 功能与证据 | 人工观察路径与画面 | 可判断的状态和缺口 | 周期 |
|---|---|---|---|
| 城中漫游 · 已见 [C01](https://www.bilibili.com/video/BV1jBgb6KEVV/?t=14)、[B02](https://www.bilibili.com/video/BV1RPbj61E8N/?t=32) | 菜单 → 待办事项 → 城中漫游，按卡片查看目标、进度、足迹和按钮。登录游戏是其中一张卡 | 1/1 配领取可提示待领。未满配前往或进行中可提示未完成。不能只看分数或红点 | 二测日常，有倒计时。重置时刻、服务器时区及跨日行为待核 |
| 足迹档位 · 已见 [B03](https://www.bilibili.com/video/BV1RPbj61E8N/?t=36)、[B06](https://www.bilibili.com/video/BV1RPbj61E8N/?t=110) | 同页左侧合计与五档礼物。合计出现 0、20、40，20 和 40 档先后出现勾 | 卡片领取、足迹增加、礼物到账分别记录。中间有动画，勾是否表示到账需复核。已实现总数、档位和本地图标交叉判断 | 同页显示倒计时，未验证是否与任务同步重置 |
| 开幕签到 · [公告](https://www.taptap.cn/moment/880178663713145952) | 公测后追加活动，七日签到可获审视弹共 10 枚。入口、解锁条件、今日格与补签规则未知 | 需区分当天可签、已签、后续未解锁。不能把登录卡当签到，也不能用邮件代替 | 七日活动，起止、跨日及常驻性未知 |
| 资源消耗 · 已见 [B08–10](https://www.bilibili.com/video/BV1RPbj61E8N/?t=114)、[C02](https://www.bilibili.com/video/BV1jBgb6KEVV/?t=36) | 待办事项 → 历练 → 日常筹备，看实战锻炼、动机分析、资金筹集。行装整顿另有列表。详情页见消耗及进入历练 | 二测见 240/240，个别行 40、个别详情 60。缺少扣除前后与结算对照，不设置上限、消耗常量或最优路线 | 回复间隔、溢出、跨日行为未知 |
| 重案回顾 · 已见 [B09](https://www.bilibili.com/video/BV1RPbj61E8N/?t=115) | 历练 → 重案回顾，观察上方本日剩余收取奖励次数 | 1/1 表示仍剩一次收取机会。未证明已通关、领奖条件满足或只能打一场 | 文案明确本日，刷新时刻及每周限制未知 |
| 采集等目标 · 已见 [B02](https://www.bilibili.com/video/BV1RPbj61E8N/?t=32)、[B06](https://www.bilibili.com/video/BV1RPbj61E8N/?t=110) | 城中漫游内查看采集物、宝箱、消耗品、地产购买、旅馆及历练类目标 | 只观察卡片数值，不假定每个目标每天都出现。未验证具体采集点、路线或扣费 | 未核实轮换和目标池 |
| 城市地产 · 已见 [B05](https://www.bilibili.com/video/BV1RPbj61E8N/?t=103) | 菜单 → 城市地产，观察里程碑、收益展示与等待时间 | 倒计时后才可操作的文案不能报可领。地产购买卡、升级、收益收取三者分开 | 看到每分钟速率和倒计时，无法确定收取间隔、日限与上限 |
| 赠礼 · 已见 [B11](https://www.bilibili.com/video/BV1RPbj61E8N/?t=1350) | 能看到赠送礼物与花束。上级路径、扣除、好感变化未验证 | 未证实是每日目标或可免费进行 | 未知 |
| 派遣 · [玩家线索](https://www.taptap.cn/moment/861664361104539888?group_id=955839) | 玩家提到委托，没找到角色派出、空槽、返还或重复派遣的成套界面 | 入口、操作、结束标记均未知。委托一词不能证明派遣系统 | 未知 |
| 每日商店 · [官方礼包公告](https://www.taptap.cn/moment/880458143438473735?group_id=955839) | 商店启幕珍赏涉及购买后登录三日，另两款特惠礼包有购买限制。未核到每日免费兑换入口 | 不推断免费商品、库存、兑换结果。付费项目排除在开发范围外 | 真相审视之匣、解谜探真之匣各 21 天刷新限购一次。每日兑换未知 |
| 周期任务 · [B07](https://www.bilibili.com/video/BV1RPbj61E8N/?t=112)、[攻略](https://www.taptap.cn/moment/861664361104539888?group_id=955839) | 城中记事可见阶段奖励。玩家称周本每日可打，未核实对应玩法和周结算入口 | 未见周倒计时或本周已领凭据，阶段进度和剩余次数均不可代替 | 周期、星期和时刻待核 |

### 补充来源与取舍

[官方版本日历](https://www.taptap.cn/moment/880767406656456062)作为后续活动复查入口。未从日历确定任务重置时间。[九游养成攻略](https://www.9game.cn/baiyinzhicheng/12273220.html)提及城市动向和内幕币兑换，缺少可核对的每日商店页面。[制作人访谈](https://www.taptap.cn/moment/878543961520605359)提及房产收益等短时玩法，没有给出完整结算条件。[Reddit 二测奖励讨论](https://www.reddit.com/r/SilverPalaceOfficial/comments/1v9hh5a/some_observations_about_gem_rewards_from_cbt2/)中有回忆性估值，未纳入任何数值规则。宣传片、站外预约活动和其他游戏的任务没有用于构建识别器。

[v0.0.4 离线导入与四态判定](offline.md) · [新增画面 B12–B15](frames.md)

## 本版实现与下一步

| 优先级 | 已交付 | 升级前需要的最少证据 |
|---|---|---|
| P0 | 手动读一帧，识别城中漫游可见卡片及历练剩余次数。无可靠证据返回未知 | 公测简中各页稳定帧、滚动前后、错页及弹窗。先验误报，再调整识别范围 |
| P1 | 地产等待和有模板时的待领判断、足迹档位、日常筹备展示、离线截图与本地裁图 | 经授权的独立裁图，含档位三种状态、跨日页面、领取前后两张稳定帧。签到需实见当天格。历练需资源标签 |
| P2 | 留存派遣、商店、周常与赠礼调查线索 | 找到独立入口、明确周期、动作成本和完成凭据才进入只读开发。没有自动输入计划 |

### 如何复用已有工程

| 参考项目和实际查看的位置 | 工程做法 | ok-sp 的取舍 |
|---|---|---|
| [ok-ww DailyTask](https://github.com/ok-oldking/ok-wuthering-waves/blob/master/src/task/DailyTask.py) · [AGPL v3](https://github.com/ok-oldking/ok-wuthering-waves/blob/master/LICENSE.txt) | 局部 OCR 读活跃分数，连续两帧一致再接受，保留有效的零 | 本版区分 0 和未知。单帧仅描述观察值，先不外推到账。后续验证档位时再检查连续帧 |
| [ok-ap ClaimDailyTask](https://github.com/ok-oldking/ok-ap/blob/main/src/tasks/onetime/claim_daily_task.py) · [AGPL v3](https://github.com/ok-oldking/ok-ap/blob/main/LICENSE) | 先定位活跃页，分开找任务按钮和限定区域内的提示图案，业务可独立注册 | 原生手动任务先核页再按列判卡片。不会根据通用红点报奖励 |
| [March7thAssistant 计划模块](https://github.com/moesnow/March7thAssistant/blob/main/module/overview/plan.py) · [GPL v3](https://github.com/moesnow/March7thAssistant/blob/main/LICENSE) | 步骤表、运行开关、周期到期和步骤状态分开，日常训练与领奖可独立规划 | 观察内容和 GUI 任务分开。缺少刷新证据时不生成每日计划、不缓存已完成 |
| [ok-genshin-impact 注册配置](https://github.com/ok-oldking/ok-genshin-impact/blob/master/config.py) | 日常、领奖和诊断注册为一次性任务，持续触发另列 | 只保留手动任务，触发列表为空。仅核对公开配置，未采用其代码或资产 |

各项目的游戏机制、业务代码、模板和坐标均未引入。ok-sp 沿用 v0.0.2 的 OK 窗口绑定、空交互、WGC、截图、日志、Qt 结果窗和本地 OCR。[DailyReadTask](../src/tasks/DailyReadTask.py) 取得同一帧的标题模板命中及 OCR 文字框，[daily.py](../src/daily.py) 仅解释数据。没有联网推理、游戏输入、定时运行或主动导航。
