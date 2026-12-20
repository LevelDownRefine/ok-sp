<p align="center"><img src="../assets/ok-sp.png" width="160" height="160" alt="ok-sp"></p>
<h1 align="center">ok-sp</h1>
<p align="center">QQ group <strong>698130590</strong></p>
<p align="center">A visual daily assistant for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.</p>
<p align="center"><strong>English</strong> · <a href="../README.md">简体中文</a></p>

This unofficial project is for study only. Use it at your own risk. Check the game rules and the scope of your authorization before use. Automated input may result in account penalties.

For the PyAppify version manager, choose the standard `-setup-0.0.32.exe` installer. The separate `-http-update.exe` installer and the portable ZIP use GitHub release packages through the app's About page. Use a separate directory when changing formats. Public downloads include 399 approved recognition templates.

## Running a daily session

1. Use the Simplified Chinese PC client at 1920 × 1080. In foreground mode, any 16:9 client from 1280 × 720 to 3840 × 2160 is accepted, for example 1366 × 768; sizes other than 1920 × 1080 are checked offline only. Other ratios are refused with the reason, and the window is never resized. Child sessions still require 1920 × 1080. Leave one game window open in the world or on the Esc menu.
2. Download the Windows x64 `-full-` ZIP from [GitHub Releases](https://github.com/Xicheng-Z/ok-sp/releases/latest), extract it and run the top-level `ok-sp.exe`. All seven tasks are available on a normal launch. A module that needs a missing template cannot claim rewards.
3. In the manual task list, select **一键日常**, enable only the tasks you intend to run, then click **运行任务** once. Keep the game in the foreground.
4. Check the result and the local report in `reports/daily/`. If a claim is unresolved, verify it manually before running again. Keep pending records intact.

![Daily task settings](daily-ui.png)

Run `ok-sp.exe --tools` for diagnostics. PyAppify uses GitHub Releases for updates. See the [test record](../TEST-RESULT.txt) and [third-party notices](../THIRD_PARTY.md) for the verification scope and license details.
