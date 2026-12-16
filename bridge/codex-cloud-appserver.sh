#!/bin/sh
# codex-cloud-appserver.sh — macOS / Linux 启动器：把 stdio 转发给同目录的 codex-cloud-appserver.py
# 可选环境变量：
#   CODEX_CLOUD_PYTHON            指定 Python 解释器（默认 python3，其次 python）
#   CODEX_CLOUD_APPSERVER_SCRIPT  指定 codex-cloud-appserver.py 路径（默认同目录）
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY="${CODEX_CLOUD_PYTHON:-}"
if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
fi
SCRIPT="${CODEX_CLOUD_APPSERVER_SCRIPT:-$DIR/codex-cloud-appserver.py}"
exec "$PY" "$SCRIPT" "$@"
