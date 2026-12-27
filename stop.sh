#!/usr/bin/env bash
# 停止机器人本体 / 控制台 —— 停掉由 start.sh 拉起的本目录服务。
#   ./stop.sh                 # 停 本体 + 控制台
#   ./stop.sh 本体             # 只停机器人本体
#   ./stop.sh 控制台           # 只停控制台
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RUNDIR="$HERE/数据/运行"

unit_of() {
  case "$1" in
    本体|machine|core|机器人)   echo "persona-machine" ;;
    控制台|web|console)        echo "persona-machine-web" ;;
    *) echo "不认识的对象：$1（用 本体 / 控制台）" >&2; exit 2 ;;
  esac
}

alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

stop_one() {
  local name="$1" pidfile="$RUNDIR/$1.pid" pid
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  if ! alive "$pid"; then
    echo "（${name} 本来就没在跑）"
    rm -f "$pidfile"
    return 0
  fi
  echo "停止 ${name}（PID ${pid}）…"
  kill "$pid" 2>/dev/null || true
  for _ in $(seq 1 20); do
    alive "$pid" || break
    sleep 0.25
  done
  alive "$pid" && kill -9 "$pid" 2>/dev/null || true
  rm -f "$pidfile"
  echo "✅ ${name} 已停止"
}

if [ $# -eq 0 ]; then
  stop_one persona-machine
  stop_one persona-machine-web
else
  stop_one "$(unit_of "$1")"
fi
