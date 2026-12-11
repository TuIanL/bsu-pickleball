#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/local-runtime-env.sh"
pickleball_prepare_path
PYTHON_BIN="$SCRIPT_DIR/../backend/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || true)"
fi
if [[ -z "$PYTHON_BIN" ]] ||
   { [[ "$PYTHON_BIN" == "/usr/bin/python3" && "$(uname -s)" == "Darwin" ]] && ! xcode-select -p >/dev/null 2>&1; }; then
  printf '%s\n' '找不到 Python 3。请先双击 install-pickleball.command 安装。' >&2
  exit 1
fi
exec "$PYTHON_BIN" "$SCRIPT_DIR/pickleball_doctor.py" --mode report "$@"
