# 🔐 Codex 认证助手 (Codex Auth Helper)

[![Version](https://img.shields.io/badge/version-1.2.0-blue.svg)](./extension/manifest.json)
[![Manifest V3](https://img.shields.io/badge/Chrome_Extension-Manifest_V3-orange.svg)](https://developer.chrome.com/docs/extensions/mv3/intro/)
[![Local Only](https://img.shields.io/badge/Security-100%25_Local-green.svg)](#-安全与隐私承诺)
[![License](https://img.shields.io/badge/License-MIT-purple.svg)](LICENSE)

**Codex 认证助手** 是一款专为 Codex 开发者设计的安全、轻量、高颜值的凭证管理与本地配置备份辅助 Chrome 扩展程序。

通过高度安全的本地沙盒机制，本插件能够帮助您一键将 ChatGPT 登录会话凭证快速安全地导出，并自动转换为符合 Codex 运行规范的 `auth.json` 配置文件。

---

## 🌿 分支 `feat/codex-cloud-bridge`

> 本分支基于原作者 **TY-DESIGN** 的 [Codex-Auth-Helper](https://github.com/balu112121/Codex-Auth-Helper)（MIT License，Copyright (c) 2026 TY-DESIGN）二次开发，原版权声明已保留在 [LICENSE](LICENSE) 中。
>
> **适用系统：Windows 10 / 11（64 位）、macOS、Linux**（Chrome 插件全平台通用；桥接器 Windows 支持 ChatGPT 桌面应用，macOS 支持桌面应用与 TUI，Linux 使用终端 TUI 模式）；需要 Chrome 与 Python 3.10+。

> **说明**：Chrome 插件只负责导出/刷新 `auth.json`，不会单独产生 Codex 界面；需要配合桥接器使用——Windows / macOS 通过 ChatGPT 桌面应用（或终端 TUI），Linux 通过终端 TUI（`./codex-cloud.sh`）。首次在插件里点一次「生成并保存 auth.json」，之后 Chrome 开着并登录 chatgpt.com 即自动刷新；Chrome 关闭后 `auth.json` 可用到 token 过期，过期后重开 Chrome 即可，桥接器会自动热重载。

当前分支在原始「Codex 认证助手」基础上做了如下扩展（详细改动对比见 [BRANCH_CHANGES.md](BRANCH_CHANGES.md)）：

> 📖 **完整使用说明请看：[TUTORIAL.md 使用教程](TUTORIAL.md)**，插件与桥接器分开安装，从安装 Python 到启动桌面应用每一步都有。
>
> 📦 也可以在仓库 **Releases** 页面分别下载：插件包 `codex-auth-helper-extension-v1.2.0.zip`（全平台通用）、Windows 桥接器一键安装程序 `codex-cloud-bridge-setup-v1.0.0.exe`（推荐）、Windows 桥接器压缩包 `codex-cloud-bridge-v1.0.0.zip`、macOS 桥接器压缩包 `codex-cloud-bridge-macos-v1.0.0.zip`、Linux 桥接器压缩包 `codex-cloud-bridge-linux-v1.0.0.zip`。

- **扩展自动刷新**：`auth.json` 改为 `conflictAction: "overwrite"` 直接覆盖 `Downloads\auth.json`；新增 `alarms`/`storage` 权限，每 5 分钟检查一次，`access_token` 变化时自动重新导出（`extension/manifest.json`、`extension/background.js`、`extension/popup/popup.js`）。
- **新增本地桥接器 `bridge/`**：`codex-cloud-appserver.py` 作为 ChatGPT 桌面应用的 stdio app-server 替代，转发到云端 Codex 后端；运行中每 5 秒检查 `Downloads\auth.json`，token 变化自动热重载并重连云端，无需重启应用。
- **新增文档**：`BRANCH_CHANGES.md`（分支与改动说明）、`LICENSE`、`.gitignore`。
- **多系统构建**：`scripts/build_release.py` 可在本地生成全平台发布包；`.github/workflows/release.yml` 在 Windows / macOS / Linux 三个 runner 上并行做语法检查与打包（Windows 用 `csc.exe` 编译启动器与一键安装 exe），推送 `v*` 标签时自动上传 Release 资产。

桥接器使用步骤：

```powershell
# Windows
pip install websocket-client
setx CODEX_CLI_PATH "<仓库路径>\bridge\codex-cloud-appserver.exe"
```

```bash
# macOS / Linux
python3 -m pip install --user websocket-client
export CODEX_CLI_PATH="<仓库路径>/bridge/codex-cloud-appserver.sh"
```

然后在 Chrome 加载本分支的 `extension` 目录并登录 `chatgpt.com`，再启动 ChatGPT 桌面应用（Linux 使用 `bridge/codex-cloud.sh` 终端 TUI 模式）即可。

---

## 🌟 核心特性

- 📡 **智能本地状态检测**：秒级检测并自动对齐当前浏览器的 ChatGPT 授权状态，直观展现头像、邮箱及订阅计划（Free / Plus / Pro）。
- ⏱️ **实时有效期倒计时**：精确读取 Token 失效时间，并在 Popup 界面上提供秒级的生存期实时倒计时。
- ⚙️ **自动化格式合成**：完美实现 JWT 仿真构造，自动生成 Codex 规范所需的 **Synthetic 签名 id_token**，实现无缝鉴权。
- 🔒 **100% 纯本地离线处理**：
  - 核心逻辑基于闭环的浏览器沙盒处理，生成的配置直接以 `data:` URL 触发下载，不留任何临时 Blob 内存漏洞。
  - **绝不经过任何第三方服务器**（零上传接口，数据不上云），完全打消您的隐私顾虑。
- 🎨 **极致美学设计**：精心打磨的毛玻璃拟物化 (Glassmorphism) UI，支持细腻的悬浮过渡、动感 Toast 反馈以及多套主题配色的极速落地页。

---

## 🚀 极速上手

### 1. 开发者模式安装 (本地加载)
1. 下载或克隆本仓库到您的本地电脑。
2. 打开 Chrome 浏览器，在地址栏输入 `chrome://extensions/` 并回车。
3. 在右上角开启 **"开发者模式" (Developer mode)** 开关。
4. 点击左上角的 **"加载已解压的扩展程序" (Load unpacked)**。
5. 选择本仓库中的 `extension` 文件夹（即包含 `manifest.json` 的目录）。
6. 安装完成后，在浏览器工具栏的“拼图”图标中找到 **Codex 认证助手** 并将其固定。

### 2. 导出 `auth.json`
1. 确保您在当前浏览器中已经登录了 [ChatGPT 官网](https://chatgpt.com/)。
2. 点击浏览器右上角的插件图标，打开 **Codex 认证助手** 弹窗。
3. 插件会自动读取已登录的会话。如果未登录，可点击 **一键前往登录**。
4. 状态识别成功后，点击 **生成并保存 auth.json**，即可一键下载已组装完毕的配置文件。

## 🔒 安全与隐私承诺

> [!IMPORTANT]
> 您的身份凭证与 Session 属于极度敏感的用户隐私，**绝对不能泄露或上传到任何服务器**！

- **零敏感数据收集**：本插件绝不收集、上传或转发任何个人隐私及凭证。
- **最小化权限声明**：仅声明 `downloads`（保存文件）、`alarms`/`storage`（定时检查与状态记录）与 `https://chatgpt.com/`（安全读取本地会话），杜绝冗余危险行为。
- **彻底的代码闭环**：您可以随时通过浏览器开发者工具 (F12) 检查 `background.js` 和 `popup.js`。没有引入任何外部不可控 CDN 第三方库，所有静态资源均本地打包。

---

## 📜 许可证

本项目基于 [MIT License](LICENSE) 开源，原作者为 **TY-DESIGN**（[balu112121/Codex-Auth-Helper](https://github.com/balu112121/Codex-Auth-Helper)），允许任何个人或团队进行自由修改与二次分发，但请务必保留原作者署名及开源协议声明。
