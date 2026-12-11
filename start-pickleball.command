#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/scripts/local-runtime-env.sh"
pickleball_prepare_path

start_website() {
  local answer
  if [[ ! -x "$SCRIPT_DIR/backend/.venv/bin/python" || ! -x "$SCRIPT_DIR/node_modules/.bin/vite" ]] ||
     ! command -v node >/dev/null 2>&1; then
    printf '%s' '第一次使用需要先安装依赖（Python、Node.js、FFmpeg 等）。现在开始安装吗？[Y/n] '
    read -r answer || return 1
    case "$answer" in
      ''|[Yy]|[Yy][Ee][Ss]) "$SCRIPT_DIR/scripts/install-mac.sh" || return $? ;;
      *) return 1 ;;
    esac
  fi

  export PICKLEBALL_OPEN_BROWSER="${PICKLEBALL_OPEN_BROWSER-1}"
  # 新会话让网站在 Terminal 窗口关闭后继续运行。
  /usr/bin/perl -MPOSIX -e 'defined(POSIX::setsid()) or die "无法创建独立的终端会话：$!\n"; exec { $ARGV[0] } @ARGV or die "无法运行 $ARGV[0]：$!\n"' \
    "$SCRIPT_DIR/scripts/start-local-runtime.sh" </dev/null
}

status=0
if start_website; then
  printf '\n%s\n' '关闭窗口后网站继续运行；要停止请双击 stop-pickleball.command。'
else
  status=$?
  printf '\n%s\n' '启动没有完成，请看上方提示。'
fi
printf '\n%s' '按回车关闭窗口…'
read -r _ || true
exit "$status"
