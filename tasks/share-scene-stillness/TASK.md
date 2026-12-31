# 旅馆和大世界共用静止判定

- 只提取 `hotel_sight.DoorEyes._still` 与 `marker_vision.Stillness` 相同的灰度采样和纹理比较到 `src/daily_flow/scene_motion.py`。
- 两边仍独立选帧、保存历史、指定阈值。不引入旅馆到大世界导航的依赖。
- 用合成帧核对首帧、纹理数量和差异边界、时间窗口及历史内容。
