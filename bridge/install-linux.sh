#!/bin/sh
# install-linux.sh — Linux 桥接器安装脚本
# 作用：安装 Python 依赖 websocket-client，并设置 CODEX_CLI_PATH 指向 codex-cloud-appserver.sh
set -u
DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PY="${CODEX_CLOUD_PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "未找到 python3。请先安装 Python 3（例如：sudo apt install python3 python3-pip）。"
  exit 1
fi

echo "[1/3] Python：$("$PY" --version 2>&1)"
if ! "$PY" -m pip install --user websocket-client 2>/dev/null; then
  if ! "$PY" -m pip install --user --break-system-packages websocket-client; then
    echo "依赖安装失败，请检查网络或手动执行：$PY -m pip install --user websocket-client"
    exit 1
  fi
fi

chmod +x "$DIR/codex-cloud-appserver.sh" "$DIR/codex-cloud.sh" 2>/dev/null || true
BRIDGE="$DIR/codex-cloud-appserver.sh"
echo "[2/3] 设置 CODEX_CLI_PATH=$BRIDGE"

# 1) 登录环境变量（systemd environment.d，桌面会话与 systemd 用户服务生效）
mkdir -p "$HOME/.config/environment.d"
echo "CODEX_CLI_PATH=$BRIDGE" > "$HOME/.config/environment.d/codex-cloud-bridge.conf"

# 2) 当前 shell 也生效（写入 ~/.bashrc 与 ~/.zshrc）
LINE="export CODEX_CLI_PATH=\"$BRIDGE\""
for PROFILE in "$HOME/.bashrc" "$HOME/.zshrc"; do
  if [ -f "$PROFILE" ]; then
    grep -Fq "$LINE" "$PROFILE" 2>/dev/null || echo "$LINE" >> "$PROFILE"
  fi
done

echo "[3/3] 安装完成。"
echo "  - 当前终端执行：export CODEX_CLI_PATH=\"$BRIDGE\"（或重新登录）"
echo "  - 桌面应用：重启应用（若应用支持 CODEX_CLI_PATH）"
echo "  - 终端 TUI：运行 $DIR/codex-cloud.sh"
