#!/usr/bin/env bash
# 机器人控制台 · 快捷入口（Linux / macOS）
# 交给 Bot 根下的共用入口，不依赖协议项目所在目录。
set -euo pipefail
# 真身在 source/runtime/（对齐 nrm packages/runtime/launcher.sh）；HERE 归到 Machine 根
HERE="$(cd "$(dirname "$0")/../.." && pwd)"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in "$HERE/.venv/bin/python" "$HERE/../.venv/bin/python" python3 /usr/bin/python3 python; do
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import yaml, ruamel.yaml' >/dev/null 2>&1; then PY="$c"; break; fi
    fi
  done
  if [ -z "$PY" ]; then
    if command -v python3 >/dev/null 2>&1; then PY=python3
    elif command -v python >/dev/null 2>&1; then PY=python
    else
      echo "找不到 python3（需要 3.8+ 且装好 requirements.txt 的依赖）：装一个，或用 PYTHON=/path/to/python3 ./machine_console.sh 指定" >&2
      exit 127
    fi
  fi
fi

# 优先用 Bot 根下的共用入口；没有就直接用协议侧共用的控制台入口（不需要 systemd 单元）
if [ -f "$HERE/../run_bridge.py" ]; then
  exec "$PY" "$HERE/../run_bridge.py" open-machine "$@"
fi
exec "$PY" "$HERE/../Bridge/source/console/scripts/console_entry.py" 机器人 "$@"
