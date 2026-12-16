<p align="center">
  <img src="assets/ok-sp.png" width="160" height="160" alt="ok-sp 金色侦探图标">
</p>
<h1 align="center">ok-sp</h1>

<p align="center">QQ 交流群 <strong>698130590</strong></p>

<p align="center">
  基于 <a href="https://github.com/ok-oldking/ok-script">ok-script</a> 的《白银之城》国服 PC 日常助手<br>
  A visual daily assistant for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/platform-Windows%20x64-3777af">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-76a9ce">
  <img alt="ok-script 3.0.26" src="https://img.shields.io/badge/ok--script-3.0.26-b56c26">
  <img alt="v0.0.19-beta1 测试版" src="https://img.shields.io/badge/beta-v0.0.19--beta1-917334">
</p>

<p align="center"><a href="docs/README.en.md">English</a> · <strong>简体中文</strong></p>
<p align="center">
  <a href="https://github.com/Xicheng-Z/ok-sp/releases/latest">Windows x64 下载</a> ·
  <a href="docs/unified-daily.md">日常使用说明</a> ·
  <a href="TEST-RESULT.txt">测试记录</a> ·
  <a href="docs/launch.md">公测研究</a> ·
  <a href="THIRD_PARTY.md">版权与许可</a>
</p>

> **仅供学习使用，风险自负。** 本项目为非官方测试版。请先核实游戏规则与适用授权，模拟操作可能导致账号处罚。

启动时自动连接已打开的游戏窗口。助手通过 WGC 截图、图像模板和本地 OCR 判断页面。点击「一键日常」的「运行任务」后才会使用前台键鼠领取奖励。

## 下载与启动

从 [GitHub Releases](https://github.com/Xicheng-Z/ok-sp/releases/latest) 任选一种 Windows x64 版本。

- **安装版** 下载以 `-http-update.exe` 结尾的安装程序，安装后从快捷方式启动。
- **便携版** 下载文件名含 `-full-` 的 ZIP，完整解压并双击 `ok-sp.exe`。不要重命名启动器或拆开 data 目录。

具备本地授权模板时，可以在任务页单独测试[单场自动战斗](docs/combat.md)和[咖啡工坊、红藤秘弈、皇家骑术竞技赛](docs/activities.md)。这些项目尚未通过实机验收，默认不加入一键日常。

## 一键日常

![一键日常任务页，左侧选择自动任务，右侧勾选需要执行的模块](docs/daily-ui.png)

**公开版不含游戏识别素材。** 只有本地具备对应模板和配置的模块才能自动领取。请勿上传或转发个人游戏截图、模板、配置和日志。

1. 使用简中 PC 客户端，客户区 1920×1080、无黑边。只打开一个游戏窗口，关闭弹窗。可从大世界或已打开的主菜单启动一键日常。
   大世界右上角快捷栏收起或展开都可以。已经在主菜单时，助手确认入口后直接进入。连续执行签到、邮件、漫游和行令时，退到主菜单即可进入下一项，最后一项完成后返回大世界。
2. 打开 `ok-sp.exe`。若游戏以管理员身份运行，确认信任本包后以管理员身份启动助手。启动和连接不会自动领奖。
3. 在「任务 → 手动」选择第一项「一键日常」。默认按城市地产、活动签到、邮件、城中漫游及足迹的顺序运行。「侦探行令」默认关闭，勾选后最后执行。需要单测时只保留目标模块。点一次「运行任务」，不要切换窗口或操作键鼠。
4. 看结果窗或 `reports/daily/`。领取结果不明时保留 `configs/daily-pending.json` 或 `configs/estate-pending.txt` 并停止。先人工核账，确认结果后再退出助手并归档对应记录。不要换目录重复尝试。

没有检测到游戏窗口时，使用 TapTap 国服桌面快捷方式的用户可点「启动游戏（TapTap）」。仅支持已核对的「白银之城.url」，最长等待 120 秒自动连接。登录、验证码和更新由你完成。已有窗口时仍然直接连接。连接成功后需手动运行一次任务。

**实机范围**　已核对普通地产收益到账，签到和邮件无待领时能返回。v0.0.16 实机从主菜单进入，漫游一次收取两项任务，足迹从 100 增至 160，随后收取行令纪事经验和行录奖励并返回大世界。足迹礼盒当时已全部领取。里程碑、签到、邮件附件和足迹礼盒实际领取、五项完整串联与新版菜单直达仍待实机验证。

**城中漫游**　待办事项默认打开「历练」时，助手确认页签状态后切回「城中漫游」一次，不会点历练的「前往」。任务和足迹礼盒分开检查。五档已勾选时仍检查可领任务，足迹不增长时需明确看到已领取，或确认原任务移出、后续任务移到首行。回执不明时停止，不重复提交。

**侦探行令**　先核对纪事经验，再检查行录当前等级奖励。仅识别已见过的布局，使用黑色「一键收取」领取已有资格的奖励。不会购买等级、解锁付费档或选择奖励。界面转场、奖励栏错位或回执不明时停止相应操作。

## 自动地产收益领取

**自动输入可能导致收益被回收或账号被封禁。** [国际服公平运营声明](https://silverpalace.elementagames.com/en-us/newsDetail?id=161)禁止第三方自动化和模拟输入。仅在运营方明确允许对应操作且符合 [ok-script 许可](https://github.com/ok-oldking/ok-script/blob/master/LICENSE.txt) 时使用。管理员权限不代表游戏授权。不能确认时只做获准的只读检查。

1. 完整解压，打开获授权的客户端，停在简中主界面或主菜单。优先使用 1920×1080、16:9 无黑边窗口。不要多开客户端或助手。
2. 启动 `ok-sp.exe`。如果 Windows 提示目标权限较高，请先退出助手。仅在信任本包且确有必要时，右键以管理员身份运行并自行确认 UAC。程序不会自动提权。
3. 程序按实际客户端文件名、窗口类和标题自动绑定。找不到唯一匹配时请打开或还原游戏、关闭多余客户端并点「重试连接」。启动或连接不会触发领取。
4. 在「任务 → 手动」选中「自动地产收益领取」，点击「运行任务」。该任务固定使用前台模拟键鼠，无需选择输入方式。运行时请勿操作键鼠或遮挡窗口，失焦即停。每次运行只处理一轮，完成后不等待下次刷新。可查看执行结果及 `logs/ok-script.log`。
5. 若提示结果不明，停止使用自动任务，先人工核对余额与冷却。`configs/estate-pending.txt` 记录本目录未核验的提交。请勿换目录、重装或清除记录来重试。只有人工确认结果后才可在退出助手时归档该文件。

复用 [ok-ww 也支持的 OK Pynput 交互](https://github.com/ok-oldking/ok-wuthering-waves/blob/master/config.py)及 WGC。自动连接时固定窗口、进程、创建时间、路径、标题、窗口类与客户区尺寸。在主界面按 Esc，经城中动向进入地产。连续读帧核对金额、标记和唯一按钮，先检查里程碑，再检查普通收益。里程碑要求红点、高亮与两项预览，提交后要求余额增量相符。普通收益要求金额归零、余额增加与领取额相符并出现冷却。实机若两项收益均为正值，一栏与预览相同且另一栏多 1，仅在该栏有正收益速率、速率与阶段及里程碑状态不变、余额稳定、冷却递减时单独报告差额并返回。冷却直接跳过。按页面逐级 Esc 返回。未核验的领取不重试，不购买、不升级、不消耗资源、不领取计划阶段奖励。

[原独立测试窗口与本地素材要求](docs/auto-estate.md)仍保留。其输入只发往本次自建窗口。实机与模拟结果分列在[测试记录](TEST-RESULT.txt)。

## 城市地产专查

在「任务 → 手动」选择「城市地产（只读核验）」。按提示手动翻页，等连续读数稳定。用户自行操作后，程序对比普通收益、两项余额变化与冷却时间。里程碑和计划阶段独立显示。离线截图页可切换到「城市地产专查」。[操作说明与验证边界](docs/estate.md)

## 离线快速开始

运行 `ok-sp.exe --tools` →「离线截图…」→「导入截图…」，无需运行游戏。可在原图拖动选区，选择模板类别，保存后重新识别。[查看使用说明和判断依据](docs/offline.md)。

总览显示当前画面的未完成、待领取、已领取和未知。模板优先，OCR 补充。公开源码不含游戏模板，已达标的礼盒缺少对应模板时会保持未知。签到、邮件状态及历练结算需要另备获授权的本地模板。

## 检查已授权的窗口

1. 本地便携包请完整解压到可写的短英文路径，例如 `D:\ok-sp`。先打开获准测试的目标窗口，保持窗口可见且未最小化。
2. 运行 `ok-sp.exe --tools`，选择「窗口诊断（只读）」。只读工具不占用日常任务列表。
3. 在「任务 → 手动」选择「截图预览」，点击「运行任务」。核对画面和分辨率。默认仅预览，打开「保存到截图目录」才会主动保存本次预览。
4. 选择「当前画面 OCR（只读）」并运行。首次加载模型可能需要等待。结果窗口中可选择、复制文字。可修改最低置信度（默认 60%），也可关闭「同时预览截图」。
5. 在授权范围内手动打开待检查的页面，等画面稳定，再运行「日常页面检查（只读）」。首选简中 16:9 无黑边窗口。任务只看当前帧，按进度、足迹及同一行的按钮核对任务。名称来自 OCR，未列出或未知均请人工复核。不会判断档位到账、整页完成或重置时间。
6. 要汇总多页，运行「日常巡检（手动翻页）」。默认 60 秒，可设 10 至 180 秒。保持同一账号，按需手动切换页面，每页等到「已确认」出现页名。连续两次读数一致才收录，地产倒计时允许变化。每页只保留最近稳定视图，同页滚动不会累加。换账号或跨日请重新运行。
7. 从「日志」查看运行情况。首次启动不注册全局热键，按需在框架设置中选择。更换客户端、调整窗口尺寸后请退出助手重新连接。TapTap 启动入口位于等待游戏窗口的对话框。

自动地产只使用 WGC。未获取画面时请检查客户端是否可见、权限级别和窗口比例。不要关闭系统或游戏保护功能。

## 从源码启动

使用 Windows x64、CPython 3.12 x64，源码目录也应使用英文路径。在项目根目录运行以下 PowerShell 命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

诊断其他已授权窗口时可设置 `OK_SP_GAME_EXE`，配合 `OK_SP_WINDOW_CLASS` 和 `OK_SP_WINDOW_TITLE` 限定窗口。此路径仅开放只读任务。移除进程名变量即可恢复自动绑定。源码运行 `python main.py --tools` 可进入本地工具。

## 工程与测试

- `main.py` 和 `src/config.py` 延续 v0.0.1 入口，改用 [ok-script 3.0.26](https://pypi.org/project/ok-script/3.0.26/)。截至 2026-12-13，PyPI 稳定版为 3.0.26，3.0.27b2 属于预发布版本。参考[官方模板](https://github.com/ok-oldking/ok-script-app)的 Qt 与 OpenVINO 配置，按本工程需要精简 ADB 依赖。
- `src/windows.py` 负责自动绑定，仅在自动任务运行时创建有窗口校验的键鼠实例。窗口查询使用 Windows 窗口与进程元数据，在本应用进程内替换 3.0.26 的窗口元数据查询函数，省略上游的命令行查询。升级框架时需复核这处接口。
- `src/tasks/` 使用 BaseTask、原生参数、调度、日志、截图和 OCR。布局参考 [ok-ap](https://github.com/ok-oldking/ok-ap) 的原生 Qt 任务页。结果窗通过 `src/preview.py` 复用 OK 的 ScreenshotView。
- `assets/features.json` 是空的 COCO 索引。可新建 `assets/templates/` 存放获授权的本地裁图。任务优先查找模板，再用同帧文字核对。默认仅有 OCR 依据。打包脚本跳过本地裁图，切勿将未授权图片提交到仓库。
- `i18n/zh_CN/LC_MESSAGES/` 提供 gettext 目录。新增语言时按区域名扩展并用 polib 编译对应 .po 文件。当前自有文案以简体中文为主。
- 使用 `py -3.12 -m unittest discover -s tests -v` 运行离线单测。实测范围见 [测试记录](TEST-RESULT.txt)。

## 打包与更新

- GitHub Actions 使用 [PyAppify](https://github.com/ok-oldking/pyappify-action) 构建原生 EXE 和更新包。本地构建需要 Windows x64、Node.js、Rust 及 PyAppify 要求的构建环境。
- 通过「关于」检查 GitHub 更新。v0.0.17 已实测版本查询，尚未实测跨版本升级。旧版升级后若未出现 EXE，请解压新版完整包。切换目录前请先核对所有待确认的领取记录。
- Mirror酱暂未启用。获得项目专属 RID 后，由维护者按[官方接入指南](https://github.com/MirrorChyan/docs)配置分发，在 `src/config.py` 设置 `MIRRORCHYAN_RID`。上传令牌仅存入 GitHub Actions 的仓库密钥。

## 隐私与使用风险

本项目任务只分析窗口像素，不读取游戏内存，不注入进程，不修改网络封包，不绕过反作弊。窗口绑定需要系统提供的窗口与进程元数据。框架具备通用调试、通知与扩展能力，勿开启不需要的远程控制、第三方插件、脚本或外发通知。

识别在本机完成。OCR 任务记录文字块数量，日常检查记录页面和识别依据。框架日志和配置仍可能包含窗口标题、程序路径等信息，诊断页、异常处理和手动保存也可能写入截图。检查 `configs/`、`logs/`、`screenshots/` 和 `cache/`，分享前先清理个人信息。启动异常可查看 `logs/startup.log`。

本项目与游戏开发商、发行商及上游项目无官方关联。截图识别也可能受到游戏规则限制，存在账号处罚、误识别和隐私风险。请自行核实授权和适用规则，不能确认允许时请勿用于游戏。项目不保证兼容性或账号安全。

详见[版权与第三方声明](THIRD_PARTY.md)及[依赖清单](DEPENDENCIES.md)。
