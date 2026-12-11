#!/usr/bin/env bash
set -euo pipefail
set -E

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_DIR="$REPO_ROOT/backend/.venv"
VENV_PY="$VENV_DIR/bin/python"
RUNTIME_DIR="${PICKLEBALL_RUNTIME_DIR:-$REPO_ROOT/.runtime}"
[[ "$RUNTIME_DIR" = /* ]] || RUNTIME_DIR="$PWD/$RUNTIME_DIR"
BACKEND_PORT="${PICKLEBALL_BACKEND_PORT:-8000}"
FRONTEND_PORT="${PICKLEBALL_FRONTEND_PORT:-5173}"
BASE_LOCK="$REPO_ROOT/backend/requirements-py311.lock"
VISION_LOCK="$REPO_ROOT/backend/requirements-vision-macos.txt"
CHECK=false
YES=false
MIRROR=""
MODELS_FROM=""
LOG_FILE=""
STEP=""
STEP_HINT=""

say() {
  printf '%s\n' "$*"
}

usage() {
  cat <<'HELP'
用法：install-pickleball.command [选项]
  --check             只检查并列出计划
  --yes               跳过提问，使用默认选项
  --mirror cn|off     使用国内镜像，或沿用现有下载配置
  --models-from 目录  从本地目录导入缺少的模型
  -h, --help          显示帮助
HELP
}

argument_error() {
  printf '参数有误：%s。用 --help 查看用法。\n' "$*" >&2
  exit 2
}

while (( $# > 0 )); do
  case "$1" in
    --check) CHECK=true ;;
    --yes) YES=true ;;
    --mirror)
      [[ $# -ge 2 && ( "$2" == "cn" || "$2" == "off" ) ]] || argument_error "--mirror 需要 cn 或 off"
      MIRROR="$2"
      shift
      ;;
    --models-from)
      [[ $# -ge 2 && -d "$2" ]] || argument_error "--models-from 需要一个已有的目录"
      MODELS_FROM="$(cd "$2" && pwd)"
      shift
      ;;
    -h|--help) usage; exit 0 ;;
    *) argument_error "未知选项 $1" ;;
  esac
  shift
done

[[ "$(uname -s)" == "Darwin" ]] || { say "此安装入口只适用于 macOS。"; exit 1; }
[[ "$EUID" != "0" && -z "${SUDO_USER:-}" ]] || { say "请用普通用户运行安装器，直接双击 install-pickleball.command。"; exit 1; }
[[ -f "$BASE_LOCK" && -f "$VISION_LOCK" && -f "$REPO_ROOT/package-lock.json" && -f "$SCRIPT_DIR/pickleball_doctor.py" ]] ||
  { say "没有找到完整的瞬境仓库。请在完整仓库中运行 install-pickleball.command。"; exit 1; }
cd "$REPO_ROOT"
export PICKLEBALL_RUNTIME_DIR="$RUNTIME_DIR"
source "$SCRIPT_DIR/local-runtime-env.sh"
if $CHECK; then
  export NVM_SYMLINK_CURRENT=false
fi
pickleball_prepare_path

if ! $CHECK; then
  mkdir -p "$REPO_ROOT/.runtime/logs" || { say "无法创建安装日志目录，请检查仓库的写入权限。"; exit 1; }
  LOG_FILE="$REPO_ROOT/.runtime/logs/install-$(date +%Y%m%d-%H%M%S).log"
  : >> "$LOG_FILE" || { say "无法写入安装日志：$LOG_FILE"; exit 1; }
  exec > >(tee -a "$LOG_FILE") 2>&1
  say "安装日志：$LOG_FILE"
fi

failure() {
  local status="$1"
  trap - ERR
  printf '%s失败。%s\n' "${STEP:-安装}" "${STEP_HINT:-请按上方提示处理后重试。}" >&2
  if [[ -n "$LOG_FILE" ]]; then
    printf '安装日志：%s\n' "$LOG_FILE" >&2
  fi
  exit "$status"
}
trap 'failure 1' ERR

confirm() {
  local answer
  if $YES; then
    return 0
  fi
  if [[ ! -t 0 ]]; then
    return 1
  fi
  printf '%s ' "$1"
  read -r answer || return 1
  case "$answer" in
    ''|[Yy]|[Yy][Ee][Ss]) return 0 ;;
    *) return 1 ;;
  esac
}

website_running() {
  local file pid port
  for file in "$RUNTIME_DIR/pids/backend.pid" "$RUNTIME_DIR/pids/frontend.pid" "$RUNTIME_DIR/pids/analysis-worker.pid"; do
    [[ -r "$file" ]] || continue
    pid="$(tr -d '[:space:]' < "$file" || true)"
    if [[ "$pid" =~ ^[1-9][0-9]*$ ]] && ps -p "$pid" >/dev/null 2>&1; then
      return 0
    fi
  done
  for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
    if command -v lsof >/dev/null 2>&1; then
      lsof -nP -t -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1 && return 0
    fi
    if command -v nc >/dev/null 2>&1; then
      nc -z -w 1 127.0.0.1 "$port" >/dev/null 2>&1 && return 0
      nc -z -w 1 ::1 "$port" >/dev/null 2>&1 && return 0
    fi
  done
  return 1
}

RUNNING=false
defer_updates() {
  if ! $RUNNING && website_running; then
    RUNNING=true
    say "网站正在运行，跳过依赖更新；请先双击 stop-pickleball.command，再重新运行安装。"
  fi
  $RUNNING
}
defer_updates || true

if [[ -z "$MIRROR" ]]; then
  if $CHECK; then
    say "国内镜像可在正式安装时选择，也可以指定 --mirror cn。"
  elif confirm '在国内网络下建议使用国内镜像加速下载（Homebrew、PyPI、npm）。使用吗？[Y/n]'; then
    MIRROR=cn
  fi
fi
BREW_INSTALL_URL=https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh
PYPI_MIRROR=https://pypi.tuna.tsinghua.edu.cn/simple

brew_default() {
  local variable="$1" default="$2" file
  if printenv "$variable" >/dev/null 2>&1; then
    return 0
  fi
  for file in /etc/homebrew/brew.env /opt/homebrew/etc/homebrew/brew.env /usr/local/etc/homebrew/brew.env \
              "$HOME/.homebrew/brew.env" "${XDG_CONFIG_HOME:-$HOME/.config}/homebrew/brew.env"; do
    if [[ -f "$file" ]] && grep -Eq "^[[:space:]]*$variable[[:space:]]*=" "$file"; then
      return 0
    fi
  done
  export "$variable=$default"
}

if [[ "$MIRROR" == "cn" ]]; then
  brew_default HOMEBREW_BREW_GIT_REMOTE https://mirrors.ustc.edu.cn/brew.git
  brew_default HOMEBREW_CORE_GIT_REMOTE https://mirrors.ustc.edu.cn/homebrew-core.git
  brew_default HOMEBREW_BOTTLE_DOMAIN https://mirrors.ustc.edu.cn/homebrew-bottles
  brew_default HOMEBREW_API_DOMAIN https://mirrors.ustc.edu.cn/homebrew-bottles/api
  BREW_INSTALL_URL=https://mirrors.ustc.edu.cn/misc/brew-install.sh
  say "使用国内镜像，保留已有的下载配置。"
fi

configure_python_mirror() {
  [[ "$MIRROR" == "cn" ]] || return 0
  local tool="$1"
  local file
  if [[ "$tool" == "uv" ]]; then
    [[ -z "${UV_DEFAULT_INDEX+x}${UV_INDEX_URL+x}${UV_INDEX+x}" ]] || return 0
    for file in "${UV_CONFIG_FILE:-/dev/null}" "$REPO_ROOT/uv.toml" "$REPO_ROOT/pyproject.toml" \
                "${XDG_CONFIG_HOME:-$HOME/.config}/uv/uv.toml" /etc/uv/uv.toml; do
      if [[ -f "$file" ]] && grep -Eq '^[[:space:]]*(default-index|index-url|index[[:space:]]*=|\[\[(tool\.uv\.)?index\]\])' "$file"; then
        return 0
      fi
    done
    export UV_DEFAULT_INDEX="${PIP_INDEX_URL-$PYPI_MIRROR}"
  else
    [[ -z "${PIP_INDEX_URL+x}" ]] || return 0
    for file in "${PIP_CONFIG_FILE:-/dev/null}" "$VENV_DIR/pip.conf" "$HOME/.pip/pip.conf" \
                "${XDG_CONFIG_HOME:-$HOME/.config}/pip/pip.conf" "$HOME/Library/Application Support/pip/pip.conf" \
                /etc/pip.conf "/Library/Application Support/pip/pip.conf"; do
      if [[ -f "$file" ]] && grep -Eiq '^[[:space:]]*index[-_]url[[:space:]]*=' "$file"; then
        return 0
      fi
    done
    export PIP_INDEX_URL="${UV_DEFAULT_INDEX-$PYPI_MIRROR}"
  fi
}

configure_npm_mirror() {
  [[ "$MIRROR" == "cn" && -z "${npm_config_registry+x}${NPM_CONFIG_REGISTRY+x}" ]] || return 0
  local file global_file user_file
  global_file="$(npm_config_logs_max=0 npm_config_update_notifier=false npm config get globalconfig 2>/dev/null || true)"
  user_file="$(npm_config_logs_max=0 npm_config_update_notifier=false npm config get userconfig 2>/dev/null || true)"
  for file in "$REPO_ROOT/.npmrc" "${user_file:-$HOME/.npmrc}" "$global_file"; do
    if [[ -f "$file" ]] && grep -Eiq '^[[:space:]]*registry[[:space:]]*=' "$file"; then
      return 0
    fi
  done
  export npm_config_registry=https://registry.npmmirror.com
}

STEP="Xcode 命令行工具"
STEP_HINT="在系统安装窗口完成安装后重试。"
CLT=true
if xcode-select -p >/dev/null 2>&1; then
  say "[1/7] Xcode 命令行工具：已安装。"
else
  CLT=false
  if $CHECK; then
    say "[1/7] Xcode 命令行工具：将会打开系统安装窗口。"
  else
    if xcode-select --install; then
      say "[1/7] 已弹出安装窗口，装完后重新双击 install-pickleball.command。"
      say "安装日志：$LOG_FILE"
      exit 1
    fi
    failure 1
  fi
fi

STEP="Homebrew"
STEP_HINT="检查网络连接和管理员权限后重试。"
BREW="$(command -v brew || true)"
for candidate in /opt/homebrew/bin/brew /usr/local/bin/brew; do
  if [[ -z "$BREW" && -x "$candidate" ]]; then
    BREW="$candidate"
  fi
done
if [[ -z "$BREW" ]]; then
  say "[2/7] Homebrew：将会安装。安装时可能需要输入开机密码。"
  if ! $CHECK; then
    confirm '现在安装 Homebrew 吗？[Y/n]' || failure 1
    brew_install="$(curl -fsSL "$BREW_INSTALL_URL")"
    if $YES; then
      NONINTERACTIVE=1 /bin/bash -c "$brew_install"
    else
      /bin/bash -c "$brew_install"
    fi
    pickleball_prepare_path
    BREW="$(command -v brew || true)"
    [[ -n "$BREW" ]] || failure 1
  fi
else
  brew_version="$("$BREW" --version)"
  say "[2/7] Homebrew：已安装 ${brew_version%%$'\n'*}。"
fi
if [[ -n "$BREW" && ! $CHECK ]]; then
  original_node="$(command -v node || true)"
  brew_environment="$("$BREW" shellenv)"
  eval "$brew_environment"
  # shellenv 可能会把较旧的 Homebrew Node 放在已有的 nvm Node 前面。
  if [[ -n "$original_node" && "$(command -v node || true)" != "$original_node" ]]; then
    export PATH="${original_node%/*}:$PATH"
  fi
  PROFILE="$HOME/.zprofile"
  if ! { [[ -f "$PROFILE" ]] && grep -Eq '^[[:space:]]*eval .*brew[[:space:]]+shellenv' "$PROFILE"; }; then
    if confirm '把 Homebrew 的 PATH 配置添加到 ~/.zprofile 吗？[Y/n]'; then
      printf '\neval "$(%q shellenv)"\n' "$BREW" >> "$PROFILE"
    fi
  fi
fi

STEP="系统组件"
STEP_HINT="查看上面的 Homebrew 输出，处理后重新运行安装。"

brew_component() {
  local formula="$1"
  say "[3/7] $formula：将会通过 Homebrew 安装。"
  if ! $CHECK; then
    "$BREW" install "$formula"
    pickleball_prepare_path
    say "[3/7] $formula：已安装。"
  fi
}

node_supported() {
  local version
  version="$(node --version 2>/dev/null)" || return 1
  [[ "$version" =~ ^v?([0-9]+)\.([0-9]+)\.[0-9]+(\+[^[:space:]]+)?$ ]] || return 1
  local major="${BASH_REMATCH[1]}" minor="${BASH_REMATCH[2]}"
  (( (major == 20 && minor >= 19) || (major == 22 && minor >= 12) || major > 22 ))
}

is_python311() {
  local version
  [[ -x "$1" ]] || return 1
  version="$("$1" --version 2>&1)" || return 1
  [[ "$version" == "Python 3.11."* ]]
}

find_python311() {
  local python
  if command -v uv >/dev/null 2>&1; then
    python="$(UV_PYTHON_DOWNLOADS=never uv python find 3.11 2>/dev/null || true)"
    if is_python311 "$python"; then
      say "$python"
      return
    fi
  fi
  for python in /opt/homebrew/opt/python@3.11/bin/python3.11 /usr/local/opt/python@3.11/bin/python3.11 \
                "$(command -v python3.11 || true)"; do
    if is_python311 "$python"; then
      say "$python"
      return
    fi
  done
  return 1
}

if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  say "[3/7] FFmpeg 和 ffprobe：已安装。"
else
  brew_component ffmpeg
fi
if node_supported; then
  say "[3/7] Node.js：已安装 $(node --version)。"
else
  brew_component node
  if ! $CHECK; then
    node_prefix="$("$BREW" --prefix node)"
    export PATH="$node_prefix/bin:$PATH"
    node_supported || { STEP_HINT="检查 PATH 中的 Node.js 版本，再重新运行安装。"; failure 1; }
  fi
fi
if command -v uv >/dev/null 2>&1; then
  say "[3/7] uv：已安装 $(uv --version)。"
else
  brew_component uv
fi
PY311="$(find_python311 || true)"
if [[ -n "$PY311" ]]; then
  say "[3/7] Python 3.11：已安装（$PY311）。"
else
  brew_component python@3.11
  if ! $CHECK; then
    PY311="$(find_python311)" || failure 1
  fi
fi

STEP="后端 Python 环境"
STEP_HINT="检查 backend 目录的写入权限和 Python 3.11 安装，再重试。"
if defer_updates; then
  say "[4/7] 后端 Python 环境：网站正在运行，跳过。"
elif is_python311 "$VENV_PY"; then
  say "[4/7] 后端 Python 环境：已有 Python 3.11。"
else
  if [[ -e "$VENV_DIR" || -L "$VENV_DIR" ]]; then
    say "[4/7] 后端 Python 环境：将会备份原目录并重新创建。"
    if ! $CHECK; then
      confirm '把原环境移到 backend/.venv.bak-<时间> 并创建新环境吗？[Y/n]' || failure 1
      backup="$VENV_DIR.bak-$(date +%Y%m%d-%H%M%S)"
      if [[ -e "$backup" || -L "$backup" ]]; then
        backup="$backup-$$"
      fi
      mv "$VENV_DIR" "$backup"
      say "原环境已保留在 $backup"
    fi
  else
    say "[4/7] 后端 Python 环境：将会创建 backend/.venv。"
  fi
  if ! $CHECK; then
    if command -v uv >/dev/null 2>&1; then
      uv venv --python "$PY311" "$VENV_DIR"
    else
      "$PY311" -m venv "$VENV_DIR"
    fi
    say "[4/7] 后端 Python 环境：已创建。"
  fi
fi

doctor_python() {
  local python
  for python in "$VENV_PY" "$PY311" "$(command -v python3 || true)"; do
    [[ -x "$python" ]] || continue
    # 没装 Xcode 工具时，系统 python3 占位程序会弹出安装窗口。
    if ! $CLT && [[ "$python" == "/usr/bin/python3" ]]; then
      continue
    fi
    if "$python" -B -c 'import sys; raise SystemExit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      say "$python"
      return
    fi
  done
  return 1
}

doctor_json() {
  # 安装目标固定为仓库中的 venv。最终自检使用用户实际配置的 Python。
  local status=0
  PICKLEBALL_PYTHON="$VENV_PY" "$DOCTOR_PY" -B "$SCRIPT_DIR/pickleball_doctor.py" \
    --repo-root "$REPO_ROOT" --json || status=$?
  (( status == 0 || status == 1 ))
}

check_status() {
  [[ -n "$DOCTOR_JSON" ]] || return 0
  "$DOCTOR_PY" -B -c '
import json, sys
checks = json.load(sys.stdin)["checks"]
print(next((item["status"] for item in checks if item["id"] == sys.argv[1]), ""))
' "$1" <<< "$DOCTOR_JSON"
}

vision_pins_match() {
  "$VENV_PY" -B - "$VISION_LOCK" <<'PY'
import importlib.metadata as metadata
import sys
from pathlib import Path

versions = {dist.metadata["Name"].lower(): dist.version for dist in metadata.distributions() if dist.metadata["Name"]}
pins = (line.split("==", 1) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if "==" in line)
raise SystemExit(any(versions.get(name) != version for name, version in pins))
PY
}

install_python_requirements() {
  local requirements="$1"
  configure_python_mirror uv
  configure_python_mirror pip
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$VENV_PY" -r "$requirements"
  else
    if ! "$VENV_PY" -m pip --version >/dev/null 2>&1; then
      "$VENV_PY" -m ensurepip
    fi
    "$VENV_PY" -m pip install -r "$requirements"
  fi
}

STEP="后端依赖"
STEP_HINT="检查下载镜像、磁盘空间和上方的 Python 依赖错误，再重试。"
DOCTOR_PY="$(doctor_python || true)"
DOCTOR_JSON=""
if [[ -n "$DOCTOR_PY" ]]; then
  if ! DOCTOR_JSON="$(doctor_json)"; then
    DOCTOR_JSON=""
    say "暂时无法获取自检结果，将按现有文件检查依赖。"
  fi
fi
if defer_updates; then
  say "[5/7] 后端依赖：网站正在运行，跳过。"
else
  if [[ "$(check_status python-lock)" == "ok" && "$(check_status python-dependencies)" == "ok" ]]; then
    say "[5/7] 后端基础依赖：与锁文件一致。"
  else
    say "[5/7] 后端基础依赖：将会按 requirements-py311.lock 安装或同步。"
    if ! $CHECK; then
      install_python_requirements "$BASE_LOCK"
      say "[5/7] 后端基础依赖：已同步。"
    fi
  fi
  if [[ "$(uname -m)" != "arm64" ]]; then
    say "[5/7] Intel Mac 跳过视觉推理依赖，可以使用基础模式。"
  elif is_python311 "$VENV_PY" && vision_pins_match && [[ "$(check_status vision-dependencies)" != "warn" && "$(check_status vision-dependencies)" != "fail" ]]; then
    say "[5/7] 视觉推理依赖：已安装指定版本。"
  else
    say "[5/7] 视觉推理依赖：将会按 requirements-vision-macos.txt 安装或同步。"
    if ! $CHECK; then
      # 顶层视觉依赖单独安装，基础锁文件包含哈希。
      if ! defer_updates; then
        install_python_requirements "$VISION_LOCK"
        say "[5/7] 视觉推理依赖：已同步。"
      fi
    fi
  fi
fi

STEP="前端依赖"
STEP_HINT="检查 Node.js 版本和 npm 下载配置后重试。"
if defer_updates; then
  say "[6/7] 前端依赖：网站正在运行，跳过。"
elif [[ ! -x "$REPO_ROOT/node_modules/.bin/vite" || "$(check_status frontend-lock)" == "warn" ]]; then
  say "[6/7] 前端依赖：将会按 package-lock.json 安装或同步。"
  if ! $CHECK; then
    configure_npm_mirror
    npm ci --no-audit --no-fund
    say "[6/7] 前端依赖：已同步。"
  fi
elif [[ "$(check_status frontend-lock)" == "ok" ]]; then
  say "[6/7] 前端依赖：与锁文件一致。"
else
  say "[6/7] 前端依赖：已找到 Vite，暂时无法确认锁文件状态，保留现有依赖。"
fi

missing_models() {
  "$DOCTOR_PY" -B -c '
import json, sys
for item in json.load(sys.stdin)["checks"]:
    names = {"detector-model", "ball-model", "court-model", "match-model-missing", "pose-model"}
    if item["id"] not in names or item["status"] == "ok":
        continue
    if item["id"] == "pose-model" and item["status"] != "fail":
        continue
    print("  " + item["title"])
    if item["hint"]:
        print("  → " + item["hint"])
' <<< "$DOCTOR_JSON"
}

unescape_model_folder() {
  "$DOCTOR_PY" -B -c '
import pathlib, shlex, sys
text = sys.argv[1].strip()
try:
    parts = shlex.split(text)
except ValueError:
    parts = []
if len(parts) == 1 and pathlib.Path(parts[0]).is_dir():
    text = parts[0]
print(text)
' "$1"
}

STEP="模型导入"
STEP_HINT="检查模型来源、校验提示和 models/ 的写入权限。"
IMPORT_FAILED=false
if [[ -z "$DOCTOR_PY" ]]; then
  say "[7/7] 模型：找不到可用的 Python 3.9 或更新版本，无法检查模型。"
else
  MODEL_NOTES=""
  if DOCTOR_JSON="$(doctor_json)"; then
    MODEL_NOTES="$(missing_models)"
  fi
  say "[7/7] 模型：检查本地权重和模型包。"
  if [[ -n "$MODEL_NOTES" && -z "$MODELS_FROM" ]] && ! $CHECK && ! $YES && [[ -t 0 ]]; then
    printf '%s\n' "$MODEL_NOTES"
    printf '%s\n' '如果有模型文件夹（例如从旧电脑或硬盘拷来的 models 文件夹），把它拖进这个窗口后按回车；直接按回车跳过：'
    read -r dragged || dragged=""
    MODELS_FROM="$(unescape_model_folder "$dragged")"
  fi
  if [[ -n "$MODELS_FROM" ]]; then
    import_args=(--from "$MODELS_FROM" --repo-root "$REPO_ROOT")
    if $CHECK; then
      import_args+=(--dry-run)
    fi
    if ! "$DOCTOR_PY" -B "$SCRIPT_DIR/import_local_models.py" "${import_args[@]}"; then
      IMPORT_FAILED=true
      say "模型导入过程中有问题，请查看上方结果。"
    fi
    if ! $CHECK && DOCTOR_JSON="$(doctor_json)"; then
      MODEL_NOTES="$(missing_models)"
    fi
  fi
  if [[ -n "$MODEL_NOTES" ]]; then
    printf '%s\n' "$MODEL_NOTES"
  fi
fi

STEP="安装后的自检"
STEP_HINT="查看上方自检结果后重试。"
if [[ -z "$DOCTOR_PY" ]]; then
  say "找不到可用的 Python，暂时无法运行自检。请完成前面的 Python 安装步骤。"
  exit 1
fi
report_ok=true
"$DOCTOR_PY" -B "$SCRIPT_DIR/pickleball_doctor.py" --mode report --repo-root "$REPO_ROOT" || report_ok=false
if $CHECK; then
  say "检查结束。"
  if $report_ok && ! $IMPORT_FAILED; then
    exit 0
  fi
  exit 1
fi
say "安装日志：$LOG_FILE"
if ! $report_ok; then
  say "安装已结束，但自检还有问题（见上方 [错误]）"
  exit 1
fi
if $IMPORT_FAILED; then
  say "安装已结束，但有模型未能导入。请查看上方导入结果。"
  exit 1
fi
say "安装完成。双击 start-pickleball.command 启动网站。"
