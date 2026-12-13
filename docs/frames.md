# 《白银之城》公开实机关键画面索引

2026-12-13 · ok-sp v0.0.3 · [研究结论与优先级](daily.md) · [最小验证方案](validation.md)

链接跳到观察点所在的整秒，播放器定位可能有约一秒偏差，相邻页切换很快，建议暂停后小步查看。分辨率是当时浏览器视频解码尺寸，不能反推出游戏渲染分辨率、UI 缩放或录制设置。仅抽看列出的片段，画面描述为人工记录，没有用视频截图跑识别。未收录视频、截图、账号信息或第三方裁图。

## B · 二测日常主样本

[白银之城日常上线干什么](https://www.bilibili.com/video/BV1RPbj61E8N/) · 时长 23:12，2026-09-05 发布。作者标注二测，发布时间晚于[二分法测试](https://silverpalace.leyuansu.com/zh-cn/newsDetail?id=13)，具体录制日和客户端构建号未知。下表以 1920×1080 为主，另标低清复查点。

| 编号与播放定位 | 能从这一帧读到什么 | 对识别的意义 |
|---|---|---|
| B01 [00:30.7](https://www.bilibili.com/video/BV1RPbj61E8N/?t=30) | 大世界右上方图标附近有 F7 提示、红点 | 入口候选。未核实触发按键，不能用红点判任务 |
| B02 [00:32.9](https://www.bilibili.com/video/BV1RPbj61E8N/?t=32) | 待办事项下的城中漫游。左侧合计 0，竖排 20、40、60、80、100。右侧四列，登录游戏 1/1、足迹 +20、领取。另见 0/150、0/2、0/1 和 0/3，前往或进行中。右下约 5 小时 40 分 | 核心正例。进度、足迹和按钮保持同列，左侧档位另算 |
| B03 [00:36.5](https://www.bilibili.com/video/BV1RPbj61E8N/?t=36) | 合计 20，20 档有勾，第一张已变成 0/150 | 卡片换位，不能记住第一格就是登录 |
| B04 [00:44.6](https://www.bilibili.com/video/BV1RPbj61E8N/?t=44) / [00:53.8](https://www.bilibili.com/video/BV1RPbj61E8N/?t=53) / [01:18.7](https://www.bilibili.com/video/BV1RPbj61E8N/?t=78) | 640×360。城市地产页左上数值由 0 到 72，中间有 3 级升至 4 级的界面 | 只记录变化，不能推断收益结算公式或扣费 |
| B05 [01:43.6](https://www.bilibili.com/video/BV1RPbj61E8N/?t=103) | 城市地产、计划阶段 8、里程碑。左上 04:03 后可领取收益，125、+183/分钟 | 间隔倒计时，「可领取」子串会误报 |
| B06 [01:45.8](https://www.bilibili.com/video/BV1RPbj61E8N/?t=105) / [01:50.4](https://www.bilibili.com/video/BV1RPbj61E8N/?t=110) | 过渡帧仍为 20 且 40 档有提示，随后合计 40，前两档有勾。下方登录、地产购买卡灰显，均为 1/1，还能看到使用消耗品等卡片 | 过渡特效和灰态要另验。不能由进度满推定已领 |
| B07 [01:52.2](https://www.bilibili.com/video/BV1RPbj61E8N/?t=112) | 待办事项第二页城中记事，阶段 7、阶段奖励、进行中 | 负例。相同父标题不代表日常，也未见周周期 |
| B08 [01:54.1](https://www.bilibili.com/video/BV1RPbj61E8N/?t=114) | 历练，左列日常筹备、潜质探索、行装整顿、手法积累、重案回顾。日常筹备下见实战锻炼、动机分析、资金筹集，右上 240/240 | 资源入口，不将右上数值当卡片进度 |
| B09 [01:55.3](https://www.bilibili.com/video/BV1RPbj61E8N/?t=115) | 历练选中重案回顾，本日剩余收取奖励次数 1/1 | 指可收取的剩余次数，无法推出已打次数 |
| B10 [01:56.2](https://www.bilibili.com/video/BV1RPbj61E8N/?t=116) | 640×360。详情页出现消耗 60、进入历练和 240/240 | 仅此页标价，未跟踪一次扣除 |
| B11 [22:31 左右](https://www.bilibili.com/video/BV1RPbj61E8N/?t=1350) | 赠送礼物界面有花束 | 存在赠礼界面，周期未知 |

B02 中还可辨认「完成 2 次日常筹备、手法积累或行装整顿」、重案回顾、希尔伯特旅馆、地产购买、采集物和宝箱等目标。各卡奖励有 +20、+40、+80 等差异。没有据此假定任务池恒定或所有卡片都必须完成。

## C · 菜单与资源入口交叉核对

[二测养成抽卡玩法功能 UI 全介绍](https://www.bilibili.com/video/BV1jBgb6KEVV/) · 时长 07:40，2026-07-24 发布，二分法测试期间，构建号未知。

| 编号与播放定位 | 解码尺寸 | 观察 |
|---|---|---|
| C01 [00:14.8](https://www.bilibili.com/video/BV1jBgb6KEVV/?t=14) | 1920×1080 | 菜单中城中大事、待办事项和城市地产为分开的入口 |
| C02 [00:36.3](https://www.bilibili.com/video/BV1jBgb6KEVV/?t=36) | 1920×1080 | 待办事项 → 历练 → 行装整顿，多行显示 40 和前往 |
| C03 [01:35.0](https://www.bilibili.com/video/BV1jBgb6KEVV/?t=95) | 1280×720 | 动机切换。非日常页负例 |

## A · 早期布局对照

[傲雪看白银之城每日任务](https://www.bilibili.com/video/BV1Fhr6BSEzG/) · 时长 02:12，2026-01-13 发布，640×360。按日期疑似同一律测试，未独立核实版本。不得沿用其坐标。

| 编号与播放定位 | 观察 |
|---|---|
| A01 [00:13.4](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=13) | 出现待办事项功能开启提示，入口可能受进度限制 |
| A02 [00:23.4](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=23) | 居中面板，上方横排 20 到 100，合计 20，采集物 3/3 和宝箱 1/1 均有领取，0/150 进行中 |
| A03 [00:28.3](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=28) / [00:33.9](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=33) | 合计 60，前三档有提示，随后出现获得物品。弹窗自身缺少任务归属 |
| A04 [00:37.5](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=37) / [01:06.3](https://www.bilibili.com/video/BV1Fhr6BSEzG/?t=66) | 历练重案回顾、日常筹备。旧版几行显示 30 和前往，不能外推公测消耗 |

## 其他检索线索

- B 站另有[加速日常](https://www.bilibili.com/video/BV1dHbL65En8/)和[二测流程](https://www.bilibili.com/video/BV1NEgQ6EEJX/)。与 B 分开索引，未拿加速版时间替代原速片段。
- YouTube [日常与资源管理章节 07:23](https://www.youtube.com/watch?v=ld-CNlxFCAk&t=443s)仅核对到章节线索，版本待核。[CGInferno 二测男主长流程 4:10:13](https://www.youtube.com/watch?v=gIV90MrRN8k&t=15013s)标记支线，另有[女主流程](https://www.youtube.com/watch?v=nrFUXga8rJA)。未核实这些视频的对应画面和分辨率，不作识别依据。
- 米游社定向检索「白银之城 每日 委托」未找到能归属本游戏且包含入口和状态的可靠样本。其他游戏的同名任务已排除。官方站、TapTap、Reddit 和攻略站见[研究报告](daily.md)。
