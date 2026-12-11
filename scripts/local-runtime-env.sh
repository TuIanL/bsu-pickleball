#!/usr/bin/env bash
# 给访达打开的终端补齐 Homebrew、uv 和 nvm 的路径。

pickleball_prepare_path() {
  local directory
  local added=""
  local nvm_home="${NVM_DIR:-${HOME:-}/.nvm}"
  local restore_nounset=false

  for directory in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin "${HOME:-}/.local/bin"; do
    [[ -d "$directory" ]] || continue
    case ":${PATH:-}:" in
      *":$directory:"*) ;;
      *) added="${added:+$added:}$directory" ;;
    esac
  done
  if [[ -n "$added" ]]; then
    export PATH="$added${PATH:+:$PATH}"
  fi

  if ! command -v node >/dev/null 2>&1 && [[ -f "$nvm_home/nvm.sh" ]]; then
    # nvm 的旧版本可能读取未定义的变量。保留调用方原来的 nounset 状态。
    case $- in
      *u*) restore_nounset=true; set +u ;;
    esac
    export NVM_DIR="$nvm_home"
    if source "$nvm_home/nvm.sh" --no-use && command -v nvm >/dev/null 2>&1; then
      nvm use --silent default >/dev/null 2>&1 || true
    fi
    if $restore_nounset; then
      set -u
    fi
  fi
}
