#!/usr/bin/env bash
# 停止机器人本体 / 控制台（persona-machine）。
#
#   ./停止.sh                 # 停 本体 + 控制台
#   ./停止.sh 本体             # 只停机器人本体
#   ./停止.sh 控制台           # 只停控制台
#
# 起：./启动.sh
set -euo pipefail

cmd="${1:-}"

unit_of() {
  case "$1" in
    本体|machine|core|机器人)   echo "persona-machine" ;;
    控制台|web|console)        echo "persona-machine-web" ;;
    *) echo "不认识的对象：$1（用 本体 / 控制台）" >&2; exit 2 ;;
  esac
}

stop_one() {
  local unit="$1"
  if systemctl --user is-active --quiet "$unit"; then
    echo "停止 ${unit}…"
    systemctl --user stop "$unit"
    echo "✅ ${unit} 已停止"
  else
    echo "（${unit} 本来就没在跑）"
  fi
}

if [ $# -eq 0 ]; then
  stop_one persona-machine
  stop_one persona-machine-web
else
  stop_one "$(unit_of "$1")"
fi
