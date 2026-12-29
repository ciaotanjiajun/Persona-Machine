#!/usr/bin/env bash
# 机器人控制台 · 顶层兼容入口；真身在 source/runtime/launcher.sh（对齐 nrm packages/runtime）
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/source/runtime/launcher.sh" "$@"
