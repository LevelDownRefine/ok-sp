# 白银之城公测日常研究与关键画面

2026-12-15 核查 · ok-sp v0.0.5 · 简中 PC 优先 · [离线导入](offline.md) · [验证单](validation.md)

**最重要的变化是城中漫游改成了横向任务行，足迹合计移到了档位下方。** 新版先读列表，保留二测卡片作兼容。视频仅供人工观察，未将其画面作为模板、离线样本或分发素材。以下区分画面、文档与待验证的程序规则。网页资料部分早于开服，具体活动和刷新仍以所在服为准。

## 关键画面

| 来源与播放规格 | 定位 | 画面依据与限制 |
|---|---|---|
| 饮思YS · B站公测开荒指南，12 月 14 日发布，1920×1080 | [03:11–03:12](https://www.bilibili.com/video/BV1Q7Ucz8EBH/?t=190) | 历练及培养目标附近的切页过程。顶部同时有多个页签，只能结合当前标题和正文判断 |
| 同一视频 | [03:13–03:15](https://www.bilibili.com/video/BV1Q7Ucz8EBH/?t=193) | 右侧按行显示名称、进度、足迹和操作。可见消耗精力 90/150 对应 +60，希尔伯特旅馆 0/1 对应 +80，房产证券 0/1 对应 +30。上方灰行有 1/1、3/3 及勾，尚缺领取前后配对 |
| 同一视频 | [03:14 附近](https://www.bilibili.com/video/BV1Q7Ucz8EBH/?t=194) | 足迹从上向下为 100、80、60、40、20，下方合计 120。达到门槛后仍需核对每档图标 |
| 同一视频 | [03:31 附近](https://www.bilibili.com/video/BV1Q7Ucz8EBH/?t=211) | 大世界也能显示技能提示，不能单凭技能栏判定交战 |
| YouTube · @yuruikame，日文竖版短片，720×1280 | [00:09](https://www.youtube.com/watch?v=6L24L-tzerQ&t=9s)、[00:13](https://www.youtube.com/watch?v=6L24L-tzerQ&t=13s)、[00:18](https://www.youtube.com/watch?v=6L24L-tzerQ&t=18s) | 地产、里程碑及建筑，随后出现任务行、登录进度与降序档位。只作布局交叉核对，不推算简中坐标 |

以上为抽看的播放位置，跳转可前后偏移约两秒。分辨率指所看视频流，原始客户区、UI 缩放和客户端构建号未核实。旧资料见[二测索引](frames.md)。

## 按优先级落实

1. **城市地产**。按[简中教程库](https://silverpalace.life/zh-hans/database/tutorials/)的地产说明，进入地产页后查看左上累积收益。区分地产收益、里程碑和其他房产内容。读取倒计时、金额及每分钟速率。倒计时优先，当前可领文字、单一正金额还需匹配本地可领标志或有效正速率。没有证据支持从单个倒计时推导固定刷新周期。待补简中可领及正常领取后的同区画面。
2. **城中漫游**。手动打开待办事项中的城中漫游，按行核对任务，另看左侧礼盒。[简中规则库](https://silverpalace.life/zh-hans/database/rules/)与[Tooltip.GG 日历](https://tooltip.gg/silver-palace/today/)给出每日 04:00 刷新依据。程序不按电脑时钟更改任务状态。任务随页面变化，未写死任务清单。缺少同档亮、暗、勾的授权配对样本，灰行和足迹溢出不能证明已领。
3. **签到与邮件**。[活动数据库](https://silverpalace.life/zh-hans/database/sign-in/)列有开幕签到和十四日推演。[官方 12 月 15 日邮件公告](https://www.taptap.cn/moment/881624132939154920)列出 15 至 17 日三次赠礼。计划发放、收到邮件、已读和领完附件是不同状态。按[邮件规则](https://silverpalace.life/zh-hans/database/rules/)还需留意有效期。分别手动打开活动日历或带附件的邮件。仅实验性识别标题与内容，需当天格或附件区和邻近状态模板才能判断。入口、实际文案、日期切换及标记均待验证。
4. **历练与副本**。见 [Prydwen 精力指南](https://www.prydwen.gg/silver-palace/guides/vitality-free-time-guide)及 [SilverPalaceBuild 模式说明](https://www.silverpalacebuild.com/guides/game-modes)。精力上限 240，自然恢复每 6 分钟一点。仅在历练分类明确时尝试读取右上唯一的 /240 数值。日常筹备资源行的标价、重案回顾等页的剩余收奖次数、实际扣除分开记录。结算需本地标题与奖励区两个模板，只提示可见。挑战次数不能直接换算成奖励次数。待补同一副本进入前、结算、返回后的精力和次数对照。
5. **基础战斗研究**。按 [Prydwen 战斗指南](https://www.prydwen.gg/silver-palace/guides/combat-system)和[简中教程](https://silverpalace.life/zh-hans/database/tutorials/)，后续先区分敌方生命、失衡相关量表与角色能量、冷却。闪避所用体力与副本精力分开。需要连续画面对照大世界、进入交战、攻击预警、闪避反击或防御、脱战与结算。缺少授权样本，尚无战斗识别或操作逻辑。
6. **统一巡检**。沿用 OK 原生一次性任务与参数。运行「日常巡检（手动翻页）」，在同一账号依次打开各页，等「已确认」出现页名再翻页。每页保留最近稳定视图，滚动后不会合并同页历史行。跨日或换账号需重开本轮。未确认页单列，不自动切页或定时操作。

## 复用与边界

直接使用 [ok-script](https://github.com/ok-oldking/ok-script) 的 FeatureSet、OCR、截图、任务队列、日志与 Qt。参考 [ok-ap 日常任务](https://github.com/ok-oldking/ok-ap/blob/main/src/tasks/onetime/claim_daily_task.py)的页面核验和局部查找，以及 [ok-ww DailyTask](https://github.com/ok-oldking/ok-wuthering-waves/blob/master/src/task/DailyTask.py)的稳定复读思路。未移植其游戏操作或素材。原生键鼠自测限于源码工具创建的本进程隐藏窗口，程序绑定保持只读。详见[测试记录](../TEST-RESULT.txt)。
