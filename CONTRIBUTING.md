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

整帧游戏截图、原始录屏、聊天记录、日志、账号名、UID、密钥和个人配置。维护者单独提供的脱敏演示请在任务卡中引用链接，不要把视频放进仓库或安装包。

## 游戏识别模板

所有玩法都适用。维护者允许使用项目资料包和获准使用的游戏画面。图片能明显改善识别时，可直接随功能 PR 提交必要的模板和清单变更，无需逐图再向维护者申请。已有模板够用时优先复用。

1. 说明来源和用途。例如资料表中的图片名，或脱敏录像的赛道、时间点和控件。用同一段画面的修改前后对照、原先漏检的正例或易误触的反例说明改善。新增控件可以说明原来无法区分的状态。
2. 仅保留识别所需的最小范围。检查账号、头像、聊天、UID、通知和图片元数据，确保没有个人信息。第三方项目、未授权来源和分发权限不明的素材不在本次授权内。
3. 按现有 `sp_auto_名称_1920x1080_x_y.png` 规则放入 `assets/templates/`。此目录默认忽略 PNG，请用 `git add -f -- assets/templates/具体文件名.png` 逐张添加，避免整目录导入。
4. 将文件的 SHA-256 和文件名按现有格式写入 `assets/templates.sha256`，同步更新 `tools/verify_release.py` 中的清单摘要和模板数量，以及 `tests/test_distribution.py` 的预期数量。保留完整性校验，按需要更新模块引用。
5. 运行 `py -3.12 -m unittest tests.test_distribution -v` 和对应玩法回归，在 PR 说明新增或替换的图片及验证范围。
