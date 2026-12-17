# silverpalace-auto 代码来源

上游：[Gloaming02/silverpalace-auto，cb9afc49b2a3a82a46810cbf821d21b014a68244](https://github.com/Gloaming02/silverpalace-auto/tree/cb9afc49b2a3a82a46810cbf821d21b014a68244)。Copyright (c) 2026 Gloaming02，见 [MIT 许可证](../licenses/silverpalace-auto-MIT.txt)。本地固定源码版本，运行时无需下载上游项目。

## 红藤秘弈

- `src/daily_flow/vine_engine/` 保留上游同名文件。`score.py` 取牌型、基础分和解析，`advise.py` 取逐牌及按知情者顺序计分、枚举组合；移除命令行入口、全局导入路径修改和 `state.json`。`strategy.py`、`rollout.py`、`planner.py` 改用包内导入，保留两手收尾、确定性抽样、候选比较与剩余出牌次数估值。单次规划共用已枚举的组合与基础行动，回合数未知时只评估当前回合。沿用原有超过目标分的保守判断。
- `market.py` 提取已核实商品的权重、组合效果、余额余量及常用牌型筛选。商品名称、效果、格位、价格、购买和回执均走 ok-sp。没有移植刷新、售出或按上游坐标购买的入口。
- `src/daily_flow/modules/vine_recog.py` 移植 `recog.py` 的亮边布局、牌顶定位、二值牌角、HSV 花色投票和上下位置检查。使用本地已有的 26 张牌角与 OK 唯一匹配复核，适配 BGR、低饱和度羽毛、八九张牌和灰纹遮蔽。按每次点击前的状态核实唯一变化。
- `pilot.py` 的选牌检查、已见牌和成长记录、`campaign.py` 的挑战重置与连续失败限制接入原任务循环。出牌、弃牌和购物分别等待新画面回执。仅处理能确认的红蔷薇界面，未移植固定位置切换角色。
- 灰纹牌不参与规划，决策索引映射回可见牌的原位置。没有已核实知情者且本回合目标超过 1200 分时，`vine_plan.py` 采用上游组合计分、两手收尾和本地留牌规则，按已见花色和每手所需分数取舍；其他已知目标使用上游多手模拟。1200 是本地策略的切换阈值，游戏目标仍按画面读取。

## 咖啡工坊

上游 `coffee/coffee.py` 的 `levels`、`tile`、`scores`、`order`、`foam` 和 `run` 有效逻辑分布在 `src/daily_flow/modules/coffee_business.py`、`coffee_order.py`、`coffee.py`、`coffee_reward.py` 及 `src/daily_flow/activities.py` 的咖啡分支。保留本地模板、火候读条与订单缓存，加入同帧图标比较、星数判断、奶泡速度补偿、峰值入口、五杯后等待下一单和双/三按钮结算。未引入自动重置、无限重开、抢占前台或默认消费。提前结束及不领奖重开均另设授权，默认关闭。详情见[活动说明](activities.md)。

## 运行与素材

截图、模板、OCR、坐标映射、输入、暂停和停止由 ok-sp 与 ok-script 负责。未引入上游 GUI、点击服务、socket、独立抓屏、在线识别或默认领奖。MIT 许可用于代码。上游截图、模板、图标、模型及其他游戏素材不在本次引入范围，新增素材需另行核实授权和隐私。
