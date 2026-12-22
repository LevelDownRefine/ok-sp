# 交接

- 记录时间：2026-12-22
- 分支与核对过的提交：feat/release-verify-150，已变基到 origin/main 9bde7f3；首个提交 c584c1b（原 12d766e），其后为独立审查修复
- 一行状态：五条验收标准已实现，独立审查提出的路径别名、包根与解释器目录、损坏包、包名写法和清单细节已修；未经真实发布流程运行
- 下一步具体动作：开 PR 请维护者审查；下一次打标签发布时观察 Preflight、Verify、Re-verify 三步的摘要
- 阻塞或待维护者决定：
  - 随包图片白名单 `IMAGES` 只有 assets/ok-sp.png 和 docs/daily-ui.png；`python/` 根目录白名单按公开 v0.0.33 的内置解释器列出，PyAppify 换解释器布局时需同步
  - AGENTS.md 和 docs/README.en.md 仍写 398 张模板，清单实际 414 张（本卡不改，也不用总数校验）
- 已做改动：tools/verify_release.py、tools/build_portable.py、.github/workflows/release.yml、tests/test_distribution.py、docs/release-check.md（详见 PR 说明）
- 已核实结论与证据：
  - 公开 v0.0.33 正式版（下载到本机临时目录，只读，不入库）在加严后的规则下包内各项仍全部通过，无误报；改名为 beta.4 后报出四处版本不符
  - 真实内置解释器 python/ 根目录只有 DLLs、Lib、Scripts、tcl、python*.exe/dll、vcruntime*.dll、LICENSE.txt、__install__.json；图片只在 tcl/ 和 site-packages/ 深处；类密钥文件只有 certifi/cacert.pem；无目录条目、链接和压缩包
  - Windows Python（WSL 互操作）读取 v0.0.33 原生启动器清单为 requireAdministrator
- 跑过的检查与结果：见 PR 说明「实际结果」；测试只经 ~/ok-sp-dev/bin/oktest（限内存 Docker）运行
- 未做（审查建议中跳过）：app.json 未知字段（如额外的 CDK）不拦截，PyAppify 升级会改字段，白名单容易误报；文件正文不扫描凭据（文档已写明）
- 待验证的假设：Windows runner 的默认 python 能运行 preflight；新测试在 windows-2022 上的路径均合法（已加清理前检查，未在 Windows 实跑）
- 等待的实机反馈：无，需要一次真实标签发布才能确认 CI 步骤
