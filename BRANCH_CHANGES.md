# 分支说明：`feat/codex-cloud-bridge`

- **分支名**：`feat/codex-cloud-bridge`
- **基线**：`main`（Codex Auth Helper 原始快照，commit `ef0340c`）
- **上游与署名**：基于原作者 **TY-DESIGN** 的 [Codex-Auth-Helper](https://github.com/balu112121/Codex-Auth-Helper)（MIT License，Copyright (c) 2026 TY-DESIGN）二次开发；原版权与许可声明保留在 [LICENSE](LICENSE)。
- **目的**：在「Codex 认证助手」扩展基础上，增加 `auth.json` 自动覆盖刷新，并附带一套本地桥接器，让 ChatGPT 桌面应用（Windows MSIX `OpenAI.Codex`）可以用网页会话 token 连接云端 Codex 后端（`wss://codex-cloud-backend.chatgpt.com/`）。

## 与 `main` 的改动对比

### 修改的文件

| 文件 | 改动 |
|---|---|
| `extension/manifest.json` | 版本 `1.1.0` → `1.2.0`；`permissions` 增加 `alarms`、`storage`；描述补充自动覆盖刷新说明 |
| `extension/background.js` | 下载改为 `conflictAction: "overwrite"` 直接覆盖 `Downloads\auth.json`；增加 `chrome.alarms` 每 5 分钟检查、`onStartup` 检查；仅在 `access_token` 变化时重新导出；导出状态写入 `chrome.storage.local`；保留原有 `fetch_session` / `download_auth_json` 消息协议，新增 `get_status` |
| `extension/popup/popup.js` | 导出成功提示改为「auth.json 已覆盖保存到 Downloads」；文件头注释标注分支 |

### 新增的文件

| 文件 | 说明 |
|---|---|
| `bridge/codex-cloud-appserver.py` | 桌面应用 stdio JSON-RPC 桥接器（Windows / macOS / Linux 通用）：本地应答部分方法，其余转发云端 Codex；处理 `features.*` 布尔化、云端沙箱路径包装/还原、`historyMode` 兼容、`initialTurnsPage` 历史加载；运行中每 5 秒检查 `Downloads\auth.json`，token 变化自动热重载并重连云端；按系统自动设置 User-Agent / `platformFamily` / `platformOs`，macOS 支持 `scutil --proxy` 代理探测 |
| `bridge/codex-cloud.py` | 可选：TUI 模式云端启动器（本地 WebSocket 代理 + `codex --remote`），Windows / macOS / Linux 通用（POSIX 下直接 `subprocess.call(cmd)` 启动 `codex`，macOS 支持 `scutil --proxy`） |
| `bridge/codex-cloud.cmd` | TUI 模式启动脚本（Windows，调用 `codex-cloud.py`） |
| `bridge/codex-cloud-appserver.sh` | macOS / Linux 桥接器启动脚本（把 stdio 转发给 `codex-cloud-appserver.py`） |
| `bridge/codex-cloud.sh` | macOS / Linux TUI 模式启动脚本（调用 `codex-cloud.py`） |
| `bridge/install-macos.command` | macOS 一键安装脚本：安装 `websocket-client`，用 `launchctl setenv` + LaunchAgent 设置 `CODEX_CLI_PATH`，并写入 `~/.zshrc` |
| `bridge/install-linux.sh` | Linux 一键安装脚本：安装 `websocket-client`，写入 `~/.config/environment.d` 与 shell 配置设置 `CODEX_CLI_PATH` |
| `scripts/build_release.py` | 跨平台构建脚本：生成插件 zip、Windows / macOS / Linux 桥接器 zip 与 Windows 一键安装 exe（Windows 下用 .NET Framework `csc.exe` 重新编译 `codex-cloud-appserver.exe` 与 setup exe） |
| `.github/workflows/release.yml` | 多系统 CI：`windows-latest` / `macos-latest` / `ubuntu-latest` 矩阵分别做 Python / shell 语法检查并构建对应平台产物；推送 `v*` 标签时自动上传/更新 Release 资产 |
| `bridge/launcher.cs` | C# stdio 启动器源码（把桌面应用 stdio 转发给 python 脚本） |
| `bridge/codex-cloud-appserver.exe` | 由 `launcher.cs` 编译的启动器（Windows） |
| `bridge/requirements.txt` | Python 依赖：`websocket-client` |
| `BRANCH_CHANGES.md` | 本文件，记录分支与改动 |
| `TUTORIAL.md` | 使用教程：插件与桥接器分开安装，包含 Python 安装、加载扩展、导出 `auth.json`、一键安装桥接器、设置 `CODEX_CLI_PATH`、启动桌面应用及常见问题 |
| `bridge/install-bridge.bat` | 桥接器一键安装脚本：安装 `websocket-client` 并设置 `CODEX_CLI_PATH` |
| `bridge/setup.cs` | 桥接器一键安装程序 `codex-cloud-bridge-setup-v1.0.0.exe` 的 C# 源码（解压内置文件到 `%LOCALAPPDATA%\CodexCloudBridge`、安装依赖并设置 `CODEX_CLI_PATH`） |
| `LICENSE` | MIT 许可证（保留原作者 TY-DESIGN 的版权声明，并注明本分支修改部分） |
| `.gitignore` | 忽略 `auth.json`、日志、`__pycache__` 等 |

## 使用方式

完整步骤见 [TUTORIAL.md](TUTORIAL.md)，简要流程：

1. 安装 Python 依赖：`pip install websocket-client`
2. Chrome 加载本分支的 `extension` 目录（`chrome://extensions/` → 开发者模式 → 加载未打包的扩展程序）。
3. 确保 Chrome 已登录 `https://chatgpt.com/`，扩展会自动把 `auth.json` 覆盖写入 `%USERPROFILE%\Downloads\auth.json`，之后每 5 分钟检查一次，token 变化时自动重新导出。
4. 设置环境变量并启动 ChatGPT 桌面应用：

```powershell
setx CODEX_CLI_PATH "<仓库路径>\bridge\codex-cloud-appserver.exe"
```

桥接器启动时读取 `Downloads\auth.json`，运行中检测到扩展更新了 token 会自动热重载并重连，无需重启应用。

## 环境变量

| 变量 | 作用 |
|---|---|
| `CODEX_CLI_PATH` | 桌面应用读取，指向 `bridge\codex-cloud-appserver.exe`（Windows）或 `bridge\codex-cloud-appserver.sh`（macOS / Linux） |
| `CODEX_CLOUD_PYTHON` | 启动器使用的 Python（Windows 默认 PATH 中 `python.exe`；macOS / Linux 默认 `python3`） |
| `CODEX_CLOUD_APPSERVER_SCRIPT` | 启动器使用的桥接脚本路径（默认同目录 `codex-cloud-appserver.py`） |
| `CODEX_AUTH_JSON` | 指定 `auth.json` 路径（默认 `~/Downloads/auth.json`，其次 `~/.codex/auth.json`；Windows 下 `~` 即 `%USERPROFILE%`） |
| `HTTPS_PROXY` / `HTTP_PROXY` | 云端连接代理（未设置时读系统代理：Windows 注册表、macOS `scutil`、Linux 环境变量） |

## 已知限制

- 云端 agent 运行在 Linux 沙箱（`/tmp/codex-cloud-agent-.../workspace`），无法读写本机文件或执行本机命令。
- 网页 `access_token` 有有效期（通常数天），依赖 Chrome 打开时扩展自动刷新；`auth.json` 中的 `refresh_token` 是网页 sessionToken，不能用于 OAuth 刷新。
- 支持系统：
  - **Windows 10 / 11（64 位）**：ChatGPT 桌面应用（MSIX 包 `OpenAI.Codex`）+ 可选 TUI。
  - **macOS（Intel / Apple Silicon）**：ChatGPT 桌面应用（依赖应用读取 `CODEX_CLI_PATH`，安装脚本通过 `launchctl setenv` + LaunchAgent 设置）；若桌面应用版本不读取该变量，使用 `./codex-cloud.sh` 终端 TUI 模式。
  - **Linux（x86_64）**：无官方 ChatGPT 桌面应用，使用 `./codex-cloud.sh` 终端 TUI 模式（需要已安装 `codex` CLI）。
