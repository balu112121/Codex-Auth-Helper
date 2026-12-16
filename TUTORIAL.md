# 使用教程

本教程包含两个独立部分，请按顺序操作：

- **第一部分：Chrome 插件（Codex 认证助手）** —— 负责读取 ChatGPT 网页登录状态，导出 `auth.json` 并自动刷新。
- **第二部分：桥接器（codex-cloud-bridge）** —— 负责让 ChatGPT 桌面应用（或终端 TUI）使用 `auth.json` 连接云端 Codex。

两部分是分开的：插件可以单独用于导出 `auth.json`；桥接器需要读取插件导出的 `auth.json` 才能工作。

> **一句话说明**：只开 Chrome 挂着插件不会直接出现 Codex 界面——插件只负责把 ChatGPT 网页登录凭证导出为 `auth.json`；还需要安装桥接器，然后通过 ChatGPT 桌面应用（Windows / macOS）或终端 TUI（macOS / Linux）使用 Codex。
>
> 首次使用需要在插件里点一次 **生成并保存 auth.json**；之后只要 Chrome 开着并登录 chatgpt.com，插件每 5 分钟自动检查并刷新。Chrome 关闭后 `auth.json` 仍可使用到 token 过期；过期后重新打开 Chrome 登录 chatgpt.com 即可，桥接器会自动热重载，不用重启桌面应用。

## 支持的系统

| 系统 | Chrome 插件 | 桥接器（桌面应用） | 桥接器（终端 TUI） |
|---|---|---|---|
| Windows 10 / 11（64 位） | 支持 | 支持（ChatGPT 桌面应用 Microsoft Store 版，包名 `OpenAI.Codex`） | 支持（需 `codex` CLI） |
| macOS（Intel / Apple Silicon） | 支持 | 支持（ChatGPT 桌面应用，需应用读取 `CODEX_CLI_PATH`） | 支持（需 `codex` CLI） |
| Linux（x86_64） | 支持 | 无官方 ChatGPT 桌面应用 | 支持（需 `codex` CLI） |

需要软件：Chrome 浏览器、Python 3.10 或更高版本；Windows 需要 ChatGPT 桌面应用（Microsoft Store 安装，显示名 ChatGPT）；macOS 需要 ChatGPT 桌面应用（官网下载）；Linux 使用终端 TUI 模式。

---

## 准备工作

如果不方便使用 Git，可以直接到本仓库的 **Releases** 页面下载，插件和桥接器分开安装：

- 插件包（所有系统通用）：`codex-auth-helper-extension-v1.2.0.zip`
- Windows 桥接器一键安装程序（推荐）：`codex-cloud-bridge-setup-v1.0.0.exe`
- Windows 桥接器压缩包：`codex-cloud-bridge-v1.0.0.zip`
- macOS 桥接器压缩包：`codex-cloud-bridge-macos-v1.0.0.zip`
- Linux 桥接器压缩包：`codex-cloud-bridge-linux-v1.0.0.zip`

也可以直接下载本仓库 ZIP，解压到固定目录，里面自带 `extension` 和 `bridge` 两个文件夹。

---

# 第一部分：Chrome 插件（Codex 认证助手）

Windows、macOS、Linux 操作相同。

## 1. 获取插件文件

- **Release 方式**：下载 `codex-auth-helper-extension-v1.2.0.zip` 并解压，得到 `extension` 文件夹。
- **源码方式**：使用仓库里的 `extension` 文件夹。

## 2. 加载到 Chrome

1. 打开 Chrome，地址栏输入 `chrome://extensions/` 回车。
2. 打开右上角的 **开发者模式**。
3. 点击左上角 **加载已解压的扩展程序**。
4. 选择 `extension` 文件夹（里面直接有 `manifest.json` 的那一层）。
5. 加载成功后，在浏览器右上角“拼图”图标里找到 **Codex 认证助手**，点击旁边的图钉把它固定到工具栏。

## 3. 登录 ChatGPT 并导出 auth.json

1. 在 Chrome 里打开 <https://chatgpt.com/> 并登录账号。
2. 点击浏览器工具栏上的 **Codex 认证助手** 图标。
3. 弹窗里能看到邮箱和套餐（Free / Plus）就说明读取成功。
4. 点击 **生成并保存 auth.json**。
5. 文件会自动保存到 Chrome 默认的下载文件夹：

```text
Windows：%USERPROFILE%\Downloads\auth.json
macOS / Linux：~/Downloads/auth.json
```

如果已有同名文件会自动覆盖。

6. 之后只要 Chrome 开着且登录着 chatgpt.com，插件每 5 分钟检查一次，发现 token 变化就自动重新导出，不需要手动点。

> 注意：`auth.json` 相当于登录凭证，不要发给别人，也不要上传到网盘或 GitHub。

---

# 第二部分：桥接器（让桌面应用连接云端 Codex）

## 1. 确认 Python 已安装

**Windows**：按 `Win + R`，输入 `cmd` 回车，在命令窗口里输入：

```bat
python --version
```

- 能看到类似 `Python 3.11.x` 就继续下一步。
- 如果提示“不是内部或外部命令”，去 <https://www.python.org/downloads/windows/> 下载安装 Python，安装第一页一定要勾选 **Add python.exe to PATH**，装完重新打开 cmd 再试。

**macOS / Linux**：打开终端，输入：

```bash
python3 --version
```

- 能看到类似 `Python 3.11.x` 就继续下一步。
- macOS 没有的话去 <https://www.python.org/downloads/macos/> 下载安装。
- Linux 没有的话执行 `sudo apt install python3 python3-pip`（Debian / Ubuntu）。

## 2. 安装桥接器（按系统选择）

### Windows 10 / 11（64 位）

#### 方式 A：一键安装程序（推荐）

下载 `codex-cloud-bridge-setup-v1.0.0.exe`，双击运行即可。安装程序会自动：

1. 把桥接器文件解压到 `%LOCALAPPDATA%\CodexCloudBridge`；
2. 安装 Python 依赖 `websocket-client`；
3. 设置环境变量 `CODEX_CLI_PATH` 指向解压后的 `codex-cloud-appserver.exe`。

看到“安装完成”后按任意键关闭窗口，然后直接跳到下一步启动 ChatGPT 桌面应用。

> 如果 Windows 提示“已保护你的电脑”，点“更多信息” → “仍要运行”即可（这是未签名 exe 的常规提示）。

#### 方式 B：压缩包安装

1. 下载 `codex-cloud-bridge-v1.0.0.zip`，解压到固定目录，例如 `C:\codex-cloud-bridge`（不要放在“下载”或桌面后删掉）。
2. 打开解压后的文件夹，双击 **`install-bridge.bat`**，它会安装 `websocket-client` 并设置 `CODEX_CLI_PATH`。

#### 方式 C：手动命令

在 cmd 里执行（把路径改成实际解压位置）：

```bat
pip install websocket-client
setx CODEX_CLI_PATH "C:\codex-cloud-bridge\codex-cloud-appserver.exe"
```

- 路径里有空格时，双引号不能省。
- `setx` 设置后**不会立刻在当前窗口生效**，需要关闭并重新打开 ChatGPT 桌面应用；如果还不生效，注销 Windows 再登录一次。
- 检查是否设置成功：新开一个 cmd，输入 `echo %CODEX_CLI_PATH%`，能打印出上面的路径就对了。

### macOS

1. 下载 `codex-cloud-bridge-macos-v1.0.0.zip`，解压到固定目录，例如 `~/CodexCloudBridge`（不要放在“下载”后删掉）。
2. 打开终端执行：

```bash
cd ~/CodexCloudBridge
chmod +x install-macos.command codex-cloud-appserver.sh codex-cloud.sh
./install-macos.command
```

也可以双击 `install-macos.command`（首次可能需要右键 → 打开）。

3. 脚本会自动安装 `websocket-client`，通过 `launchctl setenv CODEX_CLI_PATH` 设置环境变量，并写入 LaunchAgent（每次登录自动生效）和 `~/.zshrc`。
4. 手动命令方式（可选，把路径改成实际解压位置）：

```bash
python3 -m pip install --user websocket-client
launchctl setenv CODEX_CLI_PATH "$HOME/CodexCloudBridge/codex-cloud-appserver.sh"
```

检查是否设置成功：

```bash
launchctl getenv CODEX_CLI_PATH
```

### Linux

1. 下载 `codex-cloud-bridge-linux-v1.0.0.zip`，解压到固定目录，例如 `~/CodexCloudBridge`（不要放在“下载”后删掉）。
2. 打开终端执行：

```bash
cd ~/CodexCloudBridge
chmod +x install-linux.sh codex-cloud-appserver.sh codex-cloud.sh
./install-linux.sh
```

3. 脚本会自动安装 `websocket-client`，写入 `~/.config/environment.d/codex-cloud-bridge.conf`（重新登录后对桌面会话生效），并写入 `~/.bashrc` / `~/.zshrc`。
4. Linux 没有官方 ChatGPT 桌面应用，直接使用终端 TUI 模式（见下方“启动”）。

## 3. 启动

### Windows：启动 ChatGPT 桌面应用

1. 如果 ChatGPT 桌面应用之前开着，先彻底退出：任务栏右下角托盘图标右键 → 退出；或者任务管理器里结束 `ChatGPT.exe`。
2. 从开始菜单打开 **ChatGPT**。
3. 进入 Codex 界面，左侧应该能看到云端线程列表。
4. 新建一个对话，发送 `你好`，收到回复即成功。

### macOS：启动 ChatGPT 桌面应用

1. 如果 ChatGPT 桌面应用之前开着，先彻底退出（`Cmd + Q`）。
2. 重新打开 ChatGPT 桌面应用，进入 Codex 界面。
3. 新建一个对话，发送 `你好`，收到回复即成功。
4. 如果桌面应用不读取 `CODEX_CLI_PATH`（一直转圈或提示未连接），改用终端 TUI 模式（见下）。

### 终端 TUI 模式（macOS / Linux，Windows 也可用）

需要本机已安装 `codex` 命令行（例如 `npm install -g @openai/codex`，或 macOS 用 `brew install codex`），并确保 `codex` 在 PATH 中。

```bash
# macOS / Linux（在解压目录执行）
./codex-cloud.sh
```

```bat
:: Windows（在解压目录执行）
bridge\codex-cloud.cmd
```

它会读取同一份 `Downloads/auth.json`，启动终端版 Codex。

---

# 日常使用

- 平时保持 Chrome 开着并登录 chatgpt.com，插件会自动刷新 `auth.json`。
- Chrome 关闭时 `auth.json` 仍可使用，直到其中的 token 过期（通常数天）；过期后打开 Chrome 登录 chatgpt.com，插件会自动重新导出。
- 桥接器运行中每 5 秒检查一次 `Downloads/auth.json`，token 变化会自动热重载并重连云端，**不用重启桌面应用**。
- 如果某天提示未登录或连接失败：
  1. 打开 Chrome 确认 chatgpt.com 仍是登录状态；
  2. 点插件图标 → **立即导出 auth.json**（或 **刷新会话状态**）；
  3. 等几秒再在桌面应用里发消息。

---

# 常见问题

**Q：插件弹窗显示未登录 / 请先登录？**
先在 Chrome 打开 <https://chatgpt.com/> 登录，再点插件图标。

**Q：下载文件夹里没有 auth.json？**
确认插件已加载、已点击“生成并保存 auth.json”，并检查 Chrome 设置里下载位置是不是默认的“下载”文件夹。

**Q：启动桌面应用后一直转圈 / 报无法连接？**
1. 确认 `websocket-client` 已安装：Windows `pip show websocket-client`，macOS / Linux `python3 -m pip show websocket-client`；
2. 确认 `CODEX_CLI_PATH` 指向的文件真实存在且可执行：
   - Windows：`echo %CODEX_CLI_PATH%`
   - macOS：`launchctl getenv CODEX_CLI_PATH`
   - Linux：`echo $CODEX_CLI_PATH`
3. 如果电脑上有多个 Python，可以额外指定：
   - Windows：`setx CODEX_CLOUD_PYTHON "C:\Python311\python.exe"`
   - macOS / Linux：`export CODEX_CLOUD_PYTHON=/usr/local/bin/python3`
4. 完全退出 ChatGPT 桌面应用再重新打开。

**Q：网络需要代理怎么办？**
桥接器默认读取系统代理（Windows 注册表、macOS `scutil`、Linux 环境变量）；也可以手动设置：

```bat
setx HTTPS_PROXY "http://127.0.0.1:7890"
setx HTTP_PROXY "http://127.0.0.1:7890"
```

```bash
export HTTPS_PROXY="http://127.0.0.1:7890"
export HTTP_PROXY="http://127.0.0.1:7890"
```

**Q：有哪些模型？额度是哪里的？**
默认模型是 `gpt-6-luna`。额度查询接口返回的 `limitId` 是 `codex`，也就是 Codex 额度，不是 ChatGPT 聊天额度。

**Q：能读写我电脑上的文件、运行本地命令或装本地插件吗？**
不能。agent 运行在云端 Linux 沙箱里，只能聊天和操作云端工作区；本地文件和本地插件不可用。

**Q：以后想恢复成原来的桌面应用怎么办？**
删除环境变量并重启应用即可：

```bat
:: Windows
reg delete "HKCU\Environment" /v CODEX_CLI_PATH /f
```

```bash
# macOS
launchctl unsetenv CODEX_CLI_PATH
rm -f ~/Library/LaunchAgents/com.codex-cloud-bridge.env.plist
# 再从 ~/.zshrc 中删除含 CODEX_CLI_PATH 的那一行
```

```bash
# Linux
rm -f ~/.config/environment.d/codex-cloud-bridge.conf
# 再从 ~/.bashrc / ~/.zshrc 中删除含 CODEX_CLI_PATH 的那一行
```

然后到 `chrome://extensions/` 移除“Codex 认证助手”插件，必要时删除 `Downloads/auth.json`。

---

# 可选：TUI 模式

如果本机还装了 `codex` 命令行，可以运行：

- Windows：`bridge\codex-cloud.cmd`
- macOS / Linux：`./codex-cloud.sh`

它会用同一份 `Downloads/auth.json` 启动终端版 Codex。

---

# 许可证与署名

本项目基于原作者 **TY-DESIGN** 的 [Codex-Auth-Helper](https://github.com/zhishile/codex-auth-helper)（MIT License，Copyright (c) 2026 TY-DESIGN）二次开发，原版权声明保留在 [LICENSE](LICENSE) 中。本分支改动见 [BRANCH_CHANGES.md](BRANCH_CHANGES.md)。
