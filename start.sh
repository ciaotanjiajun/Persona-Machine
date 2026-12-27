#!/usr/bin/env bash
# 启动机器人本体 / 控制台 —— 直接拉起本目录 source/ 下的服务，不依赖 systemd 单元。
#
#   ./start.sh                 # 起 本体 + 控制台 —— 最常用
#   ./start.sh status          # 看现在跑没跑
#   ./start.sh 本体             # 只起机器人本体（:8080，--人格 伊蕾娜）
#   ./start.sh 控制台           # 只起控制台（:8100）
#
# 所有路径都从本脚本所在目录推出来，整个目录挪到哪都能用。
# 停：./stop.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# 选一个真的装了 yaml + ruamel 的 Python（PATH 里第一个 python3 可能是别的，依赖不全）
pick_python() {
  local c
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return 0; fi
  for c in "$HERE/.venv/bin/python" "$HERE/../.venv/bin/python" "$HERE/../.venv/bin/python3" python3 /usr/bin/python3 python; do
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import yaml, ruamel.yaml' >/dev/null 2>&1; then echo "$c"; return 0; fi
    fi
  done
  command -v python3 >/dev/null 2>&1 && echo python3 || echo python
}
PY="$(pick_python)"

DATA="$HERE/数据"
LOGDIR="$DATA/日志"
RUNDIR="$DATA/运行"

unit_of() {
  case "$1" in
    本体|machine|core|机器人)   echo "persona-machine" ;;
    控制台|web|console)        echo "persona-machine-web" ;;
    *) echo "不认识的对象：$1（用 本体 / 控制台）" >&2; exit 2 ;;
  esac
}

first_dir() {
  local d
  for d in "$1"/*/; do
    [ -d "$d" ] || continue
    basename "$d"
    return 0
  done
  return 1
}

# 读 yaml 标量行：read_scalar <文件> <键> [默认]
read_scalar() {
  local file="$1" key="$2" fallback="${3:-}" val=""
  if [ -f "$file" ]; then
    val="$(sed -n "s/^${key}:[[:space:]]*//p" "$file" | head -1 | tr -d "'\"[:space:]")"
  fi
  if [ -n "$val" ]; then echo "$val"; else echo "$fallback"; fi
}

alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

# ---- 脱离终端：关掉终端窗口不能把服务一起带走 ----
# 桌面环境的终端窗口通常有自己的 systemd app scope 的 cgroup，关窗时整组被杀 ——
# 只 setsid 换会话也不够（还在那个 cgroup 里）。优先把服务放进独立的 user transient scope；
# 用户 systemd 总线不可用时退回 setsid + 忽略 SIGHUP。
用户systemd可用() {
  local rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  command -v systemd-run >/dev/null 2>&1 || return 1
  [ -S "$rt/bus" ] || [ -S "$rt/systemd/private" ] || return 1
  XDG_RUNTIME_DIR="$rt" DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$rt/bus}" \
    systemctl --user show-environment >/dev/null 2>&1
}

# 启动脱离 <日志> <pid文件> <工作目录> <命令...>
启动脱离() {
  local logfile="$1" pidfile="$2" workdir="$3"; shift 3
  local rt="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  if 用户systemd可用; then
    (
      cd "$workdir"
      XDG_RUNTIME_DIR="$rt" DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$rt/bus}" \
        systemd-run --user --scope --quiet --collect \
          bash -c 'trap "" HUP; echo $$ > "$1"; shift; exec "$@"' _ "$pidfile" "$@"
    ) >> "$logfile" 2>&1 < /dev/null &
    return 0
  fi
  (
    cd "$workdir"
    setsid bash -c 'trap "" HUP; echo $$ > "$1"; shift; exec "$@"' _ "$pidfile" "$@" \
      >> "$logfile" 2>&1 < /dev/null &
  )
}

start_one() {
  local name="$1"
  local pidfile="$RUNDIR/$name.pid"
  local logfile="$LOGDIR/$name.log"
  local entry workdir cfgfile portkey default_port persona=""
  local port pid ok

  case "$name" in
    persona-machine)
      persona="$(first_dir "$DATA/人格")" || { echo "数据/人格/ 下没有目录，没法起本体" >&2; return 1; }
      entry="$HERE/source/launcher.py"
      workdir="$HERE/source"
      args=(--人格 "$persona")
      cfgfile="$DATA/人格/$persona/网络配置.yaml"
      portkey="listen_port"
      default_port=8080
      ;;
    persona-machine-web)
      entry="$HERE/source/console/server/service.py"
      workdir="$HERE/source/console/server"
      args=()
      cfgfile="$HERE/source/console/console_config.yaml"
      portkey="监听端口"
      default_port=8100
      ;;
    *) echo "不认识的服务：$name" >&2; return 2 ;;
  esac

  if [ -f "$pidfile" ]; then
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if alive "$pid"; then
      echo "✅ ${name} 已在运行（PID ${pid}）"
      return 0
    fi
    rm -f "$pidfile"
  fi

  if [ ! -f "$entry" ]; then
    echo "找不到入口：$entry" >&2
    return 1
  fi

  mkdir -p "$LOGDIR" "$RUNDIR"
  port="$(read_scalar "$cfgfile" "$portkey" "$default_port")"
  echo "启动 ${name}（入口 $entry，端口 ${port}）…"
  # 新会话脱离终端；$$ 写进 pid 文件后再 exec，保证记下的是服务自己的 PID
  启动脱离 "$logfile" "$pidfile" "$workdir" "$PY" "$entry" "${args[@]}"

  for _ in 1 2 3 4 5 6 7 8 9 10; do
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    alive "$pid" && break
    sleep 0.5
  done
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  if ! alive "$pid"; then
    echo "⚠ ${name} 没起来，看日志：$logfile" >&2
    [ -f "$logfile" ] && tail -n 15 "$logfile" >&2 || true
    rm -f "$pidfile"
    return 1
  fi
  echo "✅ ${name} 已启动（PID ${pid}）"

  # 等端口应答（本体首次启动要读不少 yaml，给足 30 秒）
  ok=0
  for _ in $(seq 1 60); do
    if curl -s -m 1 -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null; then
      ok=1; break
    fi
    alive "$pid" || break
    sleep 0.5
  done
  if [ "$ok" = "1" ]; then
    echo "✅ 端口 ${port} 已就绪：http://127.0.0.1:${port}/"
    return 0
  fi
  if alive "$pid"; then
    echo "ℹ ${name} 进程在跑（PID ${pid}），但端口 ${port} 还没应答；看日志：$logfile"
    return 0
  fi
  echo "⚠ ${name} 启动后退出，看日志：$logfile" >&2
  [ -f "$logfile" ] && tail -n 15 "$logfile" >&2 || true
  rm -f "$pidfile"
  return 1
}

cmd="${1:-}"
if [ "$cmd" = "status" ]; then
  echo "===== 机器人 本体 / 控制台 状态 ====="
  for name in persona-machine persona-machine-web; do
    pidfile="$RUNDIR/${name}.pid"
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if alive "$pid"; then
      echo "  ✅ ${name} 运行中（PID ${pid}）"
    else
      echo "  ⚠ ${name} 未运行"
    fi
  done
  exit 0
fi

if [ $# -eq 0 ]; then
  rc=0
  start_one persona-machine || rc=1
  start_one persona-machine-web || rc=1
  exit "$rc"
else
  start_one "$(unit_of "$1")"
fi

