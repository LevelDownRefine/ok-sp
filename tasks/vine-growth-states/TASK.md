# 红藤推演局面

- 生产代码仅改 `src/daily_flow/vine_engine/rollout.py` 和 `highscore.py`。让高分稳过与通用推演共用双射之冠和饱和集的成长计算。
- 在 `tests/test_vine_knowers.py` 核对两条推演分支的成长值彼此独立，原局面保持不变。
- 保留两种评分结果、每次推演独立的局面缓存与原有出牌选择，离线对照局面、分数和决策。
