#!/bin/sh
# codex-cloud.sh — macOS / Linux TUI 模式启动脚本（调用同目录的 codex-cloud.py）
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY="${CODEX_CLOUD_PYTHON:-}"
if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
exec "$PY" "$DIR/codex-cloud.py" "$@"
