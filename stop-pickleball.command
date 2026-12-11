#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
status=0
"$SCRIPT_DIR/scripts/stop-local-runtime.sh" || status=$?
printf '\n%s' '按回车关闭窗口…'
read -r _ || true
exit "$status"
