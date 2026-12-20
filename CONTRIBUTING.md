# 参与 ok-sp

开发前先读 [AGENTS.md 的「测试与反馈」](AGENTS.md#测试与反馈)。建议先加入 README 中的 QQ 交流群，与维护者沟通方向和所需资料。

## 认领任务

1. 可以做的工作开成任务卡 Issue，带 `任务` 标签；可以认领的另带 `可领取`，优先级用 `P0` / `P1` / `P2` 标出。
2. 想做哪张卡，就在卡下回复「认领」，写上预计的首个交付（例如「先提离线识别和单测」）。多人可做的卡会注明。
3. 做不下去或要暂停，在卡下说明，方便别人接手。目前不设认领时限，维护者会按实际参与情况调整。
4. 没有对应任务卡的新功能，先开 Issue 写一句方案，等维护者回复后再动手。错字、失效链接等小修可以直接提 PR。

## 提交 PR

- 从最新 `main` 建分支，一个 PR 只做一件事，只改任务卡写明的文件边界。
- 按 [PR 模板](.github/pull_request_template.md) 写清关联卡号（`Closes #N`，部分完成写 `Part of #N`）、改动、实际验证、证据等级和未测范围。
- 运行 `py -3.12 -m unittest discover -s tests -v`，在 PR 里写结果；跑不了的写明原因。
- 没有 Windows 时可在 WSL/Linux 的 Python 3.12 虚拟环境（装 numpy、opencv-python-headless）里运行 `python -m unittest discover -s tests -v`。依赖 pywin32、psutil 或 OK 运行库的用例会注明原因跳过，PR 里写明 Windows 用例未跑。WSL/Linux 通过只算离线合成测试，不代表 Linux 上能连接游戏、截图或输入。
- 新模块不要在顶层导入 pywin32、psutil、OK 或 Qt，改为函数内导入；确需时加入 `tests/test_platform_imports.py` 的 `NEEDS_PLATFORM` 并写明原因。Linux 环境细节、跳过原因和支持范围见 [Linux 可行性报告](docs/linux-feasibility.md)。
- 等待实机反馈的功能可以先挂在卡上，期间继续领其他卡。

## 不要提交

整帧游戏截图、录屏、日志、账号名、UID、密钥和个人配置。新模板图片须单独核对授权和隐私，不能自动加入 `assets/templates.sha256`。详见 AGENTS.md「交付与更新」。
