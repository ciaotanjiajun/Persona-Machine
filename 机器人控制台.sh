#!/usr/bin/env bash
# 机器人控制台 · 快捷入口（Linux / macOS）
# 逻辑全在 连接/源码/控制台/脚本库/控制台入口.py（两个控制台共用的那一份）：起服务 → 等端口 → 开浏览器。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1; then PY=python3
  elif command -v python >/dev/null 2>&1; then PY=python
  else
    echo "找不到 python3（需要 3.8+）：装一个，或用 PYTHON=/path/to/python3 ./机器人控制台.sh 指定" >&2
    exit 127
  fi
fi

exec "$PY" "$HERE/../连接/源码/控制台/脚本库/控制台入口.py" 机器人 "$@"
