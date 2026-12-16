#!/bin/bash
# install-macos.command — macOS 桥接器安装脚本（双击运行）
# 作用：安装 Python 依赖 websocket-client，并设置 CODEX_CLI_PATH 指向 codex-cloud-appserver.sh
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${CODEX_CLOUD_PYTHON:-python3}"

pause() {
  read -n 1 -s -r -p "按任意键关闭窗口..."
  echo
}

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "未找到 python3。请先安装 Python 3：https://www.python.org/downloads/macos/"
  pause
  exit 1
fi

echo "[1/3] Python：$("$PY" --version 2>&1)"
if ! "$PY" -m pip install --user websocket-client; then
  echo "依赖安装失败，请检查网络后重试。"
  pause
  exit 1
fi

chmod +x "$DIR/codex-cloud-appserver.sh" "$DIR/codex-cloud.sh" 2>/dev/null || true
BRIDGE="$DIR/codex-cloud-appserver.sh"
echo "[2/3] 设置 CODEX_CLI_PATH=$BRIDGE"

# 1) 当前图形会话立即生效
launchctl setenv CODEX_CLI_PATH "$BRIDGE" 2>/dev/null || true

# 2) 每次登录自动设置（LaunchAgent）
PLIST="$HOME/Library/LaunchAgents/com.codex-cloud-bridge.env.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.codex-cloud-bridge.env</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/launchctl</string>
    <string>setenv</string>
    <string>CODEX_CLI_PATH</string>
    <string>$BRIDGE</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
EOF
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST" 2>/dev/null || true

# 3) 终端里也生效（写入 ~/.zshrc）
LINE="export CODEX_CLI_PATH=\"$BRIDGE\""
if [ -f "$HOME/.zshrc" ]; then
  grep -Fq "$LINE" "$HOME/.zshrc" 2>/dev/null || echo "$LINE" >> "$HOME/.zshrc"
else
  echo "$LINE" > "$HOME/.zshrc"
fi

echo "[3/3] 安装完成。"
echo "  - 桌面应用：完全退出并重新打开 ChatGPT 桌面应用（若应用支持 CODEX_CLI_PATH）。"
echo "  - 终端 TUI：运行 $DIR/codex-cloud.sh"
pause
