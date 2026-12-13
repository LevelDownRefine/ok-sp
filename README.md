# ok-sp · 白银之城视觉助手

Windows x64 · v0.0.2 测试版 · 非官方

基于 [ok-script](https://github.com/ok-oldking/ok-script) 的纯视觉工具，用于验证目标窗口能否正常截图和识别文字。当前只提供两个手动任务，没有游戏流程、内置游戏进程名或识别模板。**尚未在《白银之城》实测。**

## 首次使用

1. 本地便携包请完整解压到可写的短英文路径，例如 `D:\ok-sp`。先打开获准测试的目标窗口，保持窗口可见且未最小化。
2. 双击 `ok-sp.cmd`，选择目标窗口后点击「进入助手」。手动输入时只填任务管理器「详细信息」中的实际文件名，含 `.exe`。GitHub 源码压缩包不含运行环境，见下方源码启动方式。
3. 在「任务 → 手动」选择「截图预览」，点击「运行任务」。核对画面和分辨率。默认仅预览，打开「保存到截图目录」才会主动保存本次预览。
4. 选择「当前画面 OCR（只读）」并运行。首次加载模型可能需要等待。结果窗口中可选择、复制文字。可修改最低置信度（默认 60%），也可关闭「同时预览截图」。
5. 从「日志」查看运行情况。首次启动不注册全局热键，按需在框架设置中选择。目标切换时退出后重开，重新选择窗口。右上角的启动按钮是框架通用控件，本项目不代启动游戏。

窗口列表按进程文件名与当时的标题筛选。若标题会变化，可手填进程名。同名多开时框架可能选择其中面积较大的窗口，先预览确认。没有画面时检查目标、权限级别与最小化状态。框架优先使用 WGC，取帧失败时可能回退到 BitBlt，请以日志中的实际后端为准。请勿为此停用系统或游戏保护功能。

## 从源码启动

使用 Windows x64、CPython 3.12 x64，源码目录也应使用英文路径。在项目根目录运行以下 PowerShell 命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

可选环境变量 `OK_SP_GAME_EXE` 指定经确认的进程名以跳过选择器。配合 `OK_SP_WINDOW_CLASS` 和 `OK_SP_WINDOW_TITLE` 可限定窗口类和标题。需要恢复窗口选择器时移除进程名变量。

## 工程与测试

- `main.py` 和 `src/config.py` 延续 v0.0.1 入口，改用 [ok-script 3.0.26](https://pypi.org/project/ok-script/3.0.26/)。截至 2026-12-13，PyPI 稳定版为 3.0.26，3.0.27b2 属于预发布版本。参考[官方模板](https://github.com/ok-oldking/ok-script-app)的 Qt 与 OpenVINO 配置，按本工程需要精简 ADB 依赖。
- `src/windows.py` 负责明确选窗和适配原生空交互。窗口查询只需要进程映像路径，在本应用进程内替换 3.0.26 的窗口元数据查询函数，省略上游的命令行查询。升级框架时需复核这处接口。
- `src/tasks/` 使用 BaseTask、原生参数、调度、日志、截图和 OCR。布局参考 [ok-ap](https://github.com/ok-oldking/ok-ap) 的原生 Qt 任务页。结果窗通过 `src/preview.py` 复用 OK 的 ScreenshotView。
- `assets/features.json` 是空的 COCO 索引，`assets/templates/` 预留给获授权素材。识别当前全帧，预览等比例缩放。后续可按真实截图使用 OK 相对坐标、模板匹配和不同分辨率测试。
- `i18n/zh_CN/LC_MESSAGES/` 提供 gettext 目录。新增语言时按区域名扩展并用 polib 编译对应 .po 文件。当前自有文案以简体中文为主。
- 使用 `py -3.12 -m unittest discover -s tests -v` 运行离线单测。实测范围见 [测试记录](TEST-RESULT.txt)。

## 打包与更新

- 本机便携构建使用 `py -3.12 tools/build_portable.py`，下载并校验 Python 官方嵌入包，按哈希锁安装依赖，输出 `dist/ok-sp-win-x64.zip`。独立 ZIP 无 Git 元数据，关闭启动器更新检查，升级时请在新目录解压新版。
- [PyAppify](https://github.com/ok-oldking/pyappify) 路径使用根目录的 `pyappify.yml`，指向本仓库。可将上游启动器与该配置置于同一空目录，准备 Python 3.12 环境并从 Git 获取工程。Git 工作副本保留框架的 PyAppify standalone 更新入口。尚未验证启动器安装、版本标签更新和回滚。当前没有在 GitHub 分发第三方启动器或离线运行库。

## 隐私与使用风险

本项目任务只分析窗口像素，不读取游戏内存，不注入进程，不修改网络封包，不模拟键鼠，不绕过反作弊。窗口绑定需要系统提供的窗口与进程元数据。框架具备通用调试、通知与扩展能力，勿开启不需要的远程控制、第三方插件、脚本或外发通知。

识别在本机完成。日常 OCR 任务只向任务日志写入数量。框架日志和配置仍可能包含窗口标题、程序路径等信息，诊断页、异常处理和手动保存也可能写入截图。检查 `configs/`、`logs/`、`screenshots/` 和 `cache/`，分享前先清理个人信息。启动异常可查看 `logs/startup.log`。

本项目与游戏开发商、发行商及上游项目无官方关联。截图识别也可能受到游戏规则限制，存在账号处罚、误识别和隐私风险。请自行核实授权和适用规则，不能确认允许时请勿用于游戏。项目不保证兼容性或账号安全。

详见[版权与第三方声明](THIRD_PARTY.md)及[依赖清单](DEPENDENCIES.md)。
