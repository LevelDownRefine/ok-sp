# 本地 MCP 调试

在 Windows 的 ok-sp 源码仓库中，用已有 Python 3.12 开发环境和项目锁定的 ok-script 3.0.26。先退出同一仓库的助手，手动打开一个可见的简中游戏窗口，再在仓库根目录执行：

```powershell
python tools/dev_mcp.py
```

这是单独的无界面开发进程。它复用正式入口的游戏绑定、任务注册和配置选项，不会启动游戏或自动运行任务。开发设置保存在 `configs/mcp-dev/`。启动器不修改正式入口的 MCP 默认开关，待核验记录仍由项目原有机制保护。

服务只监听 `127.0.0.1`，默认分配空闲端口。可指定 `--port 8765`，端口冲突时以实际连接记录为准。通过 ok-script 的 `discover_mcp_servers` 读取本项目活动实例，客户端使用其 URL 和 Bearer 凭据。不要把连接文件或令牌发给他人、加入 Git 或上传到云端。只连接可信的本机客户端，任务文件以当前进程权限执行。

1. 连接后调用 `list_skills` 和 `get_skill("develop")`，修改既有任务再读 `get_skill("reload-tasks")`。用 `list_tasks` 核对任务 ID 和源文件。
2. 通过 `screenshot` 核对初始画面。仅在获准测试的环境中使用 `run_task`，传入带有起始状态恢复、验证和结果断言的测试任务文件绝对路径。用 `get_run_status` 等待结束，检查 `logs/mcp/` 下本次运行记录。
3. 只改了注册任务所在文件时，可调用 `reload_tasks` 并传入 `list_tasks` 给出的 ID，例如 `src.tasks.HotelTask.HotelTask`。等状态为 `succeeded` 后再运行验证。重载本身不会执行游戏任务。
4. 修改 `src/daily_flow/modules/` 等被导入的辅助模块、新增任务注册或修改启动配置后，先停止任务，等清理完成，再退出本次开发进程并重新启动、连接。仅重载入口任务不会刷新这些缓存。

关闭前先断开客户端的长连接，再在开发终端按 Ctrl+C，或只对本次开发实例调用 `exit_process`。若客户端仍在连接，服务退出可能需要约 5 秒。默认的 `logs/mcp/connection.json` 可能是历史记录，以活动实例发现结果为准。
