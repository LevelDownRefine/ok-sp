# 交接

CombatTask 继承 BaseSPTask。省略 frame 时读取 self.frame，传帧时直接复用。需要区分两页时只调用一次 main_page。
悬赏和街头追捕沿用 detective 模式。主菜单第二页继续由悬赏识别。
验证范围为本地单元测试和模拟流程，未操作游戏。
