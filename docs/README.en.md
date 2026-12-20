<p align="center"><img src="../assets/ok-sp.png" width="160" height="160" alt="ok-sp"></p>
<h1 align="center">ok-sp</h1>
<p align="center">QQ group <strong>698130590</strong></p>
<p align="center">A visual daily assistant for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.</p>
<p align="center"><strong>English</strong> · <a href="../README.md">简体中文</a></p>

This unofficial project is for study only. Use it at your own risk. Check the game rules and the scope of your authorization before use. Automated input may result in account penalties.

For the PyAppify version manager, choose the standard `-setup-0.0.29.exe` installer. The separate `-http-update.exe` installer and the portable ZIP use GitHub release packages through the app's About page. Use a separate directory when changing formats. Public downloads include 398 approved recognition templates.

## Running a daily session

1. Use the Simplified Chinese PC client at 1920 × 1080. Any 16:9 client from 1280 × 720 to 3840 × 2160 is accepted, for example 1366 × 768; sizes other than 1920 × 1080 are checked offline only. Other ratios are refused with the reason, and the window is never resized. Leave one game window open in the world or on the Esc menu.
2. Download the Windows x64 `-full-` ZIP from [GitHub Releases](https://github.com/Xicheng-Z/ok-sp/releases/latest), extract it and run the top-level `ok-sp.exe`. All seven tasks are available on a normal launch. A module that needs a missing template cannot claim rewards.
3. In the manual task list, select **一键日常**, enable only the tasks you intend to run, then click **运行任务** once. Keep the game in the foreground.
4. Check the result and the local report in `reports/daily/`. If a claim is unresolved, verify it manually before running again. Keep pending records intact.

![Daily task settings](daily-ui.png)

Run `ok-sp.exe --tools` for diagnostics. PyAppify uses GitHub Releases for updates. See the [test record](../TEST-RESULT.txt) and [third-party notices](../THIRD_PARTY.md) for the verification scope and license details.

## Installing and updating with OK-Manager

[OK-Manager](https://github.com/ok-oldking/ok-manager/releases/latest) is a separate upstream app. It lists this project from **v0.1.57**; check its version under **About**. Labels below are from OK-Manager v0.1.59's English UI strings and have not been walked through on a real PC. The full Chinese guide is in [ok-manager.md](ok-manager.md).

1. **Check the version.** From v0.1.51 to v0.1.56, the catalog entry **OK-SP (Silver Palace)** (Chinese UI: 「OK-SP（白银之城助手）」) is Els00Qan's project, not this one. Older versions do not list Silver Palace. To update OK-Manager itself, click **Check for Updates** in **About**, then **Update & Restart**, or reinstall from the `-setup.exe` file on its latest release.
2. **Add the project.** On **Projects**, click **Add Project** → **Built-in project…** and choose **Silver Palace ok-sp (Xicheng-Z)**. Two projects are named ok-sp, so check the author in brackets. This one is Xicheng-Z; **Silver Palace ok-sp (Els00Qan)** is a different project.
3. **Choose a source.** **Download from GitHub** is free and installs stable releases only. **Download from MirrorChyan** needs a CDK and uses the `stable` channel. If ok-sp is already on your PC, choose **Use Existing Local Install** and select the folder with `ok-sp.exe`. Nothing is downloaded, online updates still work, and your settings and pending-claim records stay in that folder's `configs` directory.
4. **Turn on updates.** Expand the project card and tick **Update before run**. OK-Manager then checks for updates before manual and queued runs. Turn on **In queue** to add it to the queue. **Check All Updates** on **Projects** also updates projects.

If there is no **Update before run** option, check in this order: the OK-Manager version, whether ok-sp was added as a **Custom script…** (custom scripts are not updated; add it again as a built-in project), whether the card is the Xicheng-Z project, and whether an existing local install should be added with **Use Existing Local Install**. You never need to delete an old folder or extract a new package over it. Choosing GitHub or MirrorChyan installs into OK-Manager's own folder, so settings and pending records in an old folder do not move with it. To take an old card off the list, use **Uninstall** → **Keep files**, which removes only OK-Manager's settings for it.

Updating OK-Manager does not update ok-sp, and updating ok-sp does not update OK-Manager. Copies of ok-sp you run without OK-Manager update from ok-sp's own About page.

OK-Manager does not show beta builds. Beta tags are named `vX.Y.Z-beta.N` and are marked Pre-release on GitHub. OK-Manager's GitHub source sets `includePrereleases: false` and its MirrorChyan source uses the `stable` channel. To try a beta, download `ok-sp-win32-Windows-full-vX.Y.Z-beta.N.zip` from a Pre-release on [Releases](https://github.com/Xicheng-Z/ok-sp/releases), optionally check it against `SHA256SUMS.txt`, and extract it to a new empty folder, not into OK-Manager's install folder or an existing ok-sp folder. Close the running ok-sp, then start the top-level `ok-sp.exe`. The beta keeps its own settings. Run it manually and do not add it to OK-Manager.
