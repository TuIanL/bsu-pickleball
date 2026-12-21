#!/bin/bash
set -euo pipefail
[[ $# -eq 1 ]] || { echo 'usage: bash stop.sh T' >&2; exit 2; }
T=$(cd "$1" && pwd -P)
envfile="$T/runtime/e2b.env"
[[ -f "$envfile" && ! -L "$envfile" && "$(cat "$T/runtime/fixture-root")" == "$T" ]] || exit 1
value() { awk -F= -v key="$1" '$1==key {print $2}' "$envfile"; }
for name in VITE BACKEND; do
  pid=$(value "${name}_PID")
  expected=$(value "${name}_IDENTITY")
  [[ "$pid" =~ ^[1-9][0-9]+$ && "$expected" =~ ^[0-9a-f]{64}$ ]] || exit 1
  if kill -0 "$pid" 2>/dev/null; then
    # 与 start.sh 一致地固定 C 区域设置，否则中文路径的 ps 输出不同、哈希对不上
    actual=$(LC_ALL=C ps -ww -p "$pid" -o lstart=,command= | shasum -a 256 | awk '{print $1}')
    [[ "$actual" == "$expected" ]] || { echo "PID identity changed: $name, refusing signal" >&2; exit 1; }
    kill -TERM "$pid"
    for ((i=0; i<60; i++)); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then echo "$name still running" >&2; exit 1; fi
  fi
done
mv "$envfile" "$T/runtime/stopped-$(date +%s)-$$.env"
