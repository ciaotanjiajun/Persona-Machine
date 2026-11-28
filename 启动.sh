#!/usr/bin/env bash
# 启动机器人本体 / 控制台（persona-machine）。
#
#   ./启动.sh                 # 起 本体 + 控制台 —— 最常用
#   ./启动.sh status          # 看现在跑没跑
#   ./启动.sh 本体             # 只起机器人本体（:8080，--人格 伊蕾娜）
#   ./启动.sh 控制台           # 只起控制台（:8100）
#
# 停：./停止.sh
# 跟连接侧的 启动.sh 同款，用 systemctl --user 管（开机自启也走 systemd）。
set -euo pipefail

cmd="${1:-}"

# 平台名 → 单元名
unit_of() {
  case "$1" in
    本体|machine|core|机器人)   echo "persona-machine" ;;
    控制台|web|console)        echo "persona-machine-web" ;;
    *) echo "不认识的对象：$1（用 本体 / 控制台）" >&2; exit 2 ;;
  esac
}

# 起一个单元，等它起来，报告结果
start_one() {
  local unit="$1"
  echo "启动 ${unit}…"
  systemctl --user start "$unit"
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    systemctl --user is-active --quiet "$unit" && break
    sleep 0.5
  done
  if systemctl --user is-active --quiet "$unit"; then
    echo "✅ ${unit} 已启动"
    systemctl --user status "$unit" --no-pager 2>&1 | head -4
  else
    echo "⚠ ${unit} 没起来，看日志：" >&2
    systemctl --user status "$unit" --no-pager 2>&1 | head -12 >&2
    journalctl --user -u "$unit" -n 12 --no-pager >&2 || true
    return 1
  fi
}

if [ "$cmd" = "status" ]; then
  echo "===== 机器人 本体 / 控制台 状态 ====="
  for unit in persona-machine persona-machine-web; do
    run=$(systemctl --user is-active "$unit" 2>&1)
    en=$(systemctl --user is-enabled "$unit" 2>&1)
    printf '  %-22s 运行=%s 自启=%s\n' "$unit" "$run" "$en"
  done
  exit 0
fi

# 不传 → 本体 + 控制台；传了 → 只起那一个
if [ $# -eq 0 ]; then
  start_one persona-machine
  start_one persona-machine-web
else
  start_one "$(unit_of "$1")"
fi
