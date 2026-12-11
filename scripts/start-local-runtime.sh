#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/local-runtime-env.sh"
pickleball_prepare_path

BACKEND_DIR="$REPO_ROOT/backend"
RUNTIME_DIR="${PICKLEBALL_RUNTIME_DIR:-$REPO_ROOT/.runtime}"
[[ "$RUNTIME_DIR" = /* ]] || RUNTIME_DIR="$PWD/$RUNTIME_DIR"
PID_DIR="$RUNTIME_DIR/pids"
LOG_DIR="$RUNTIME_DIR/logs"

BACKEND_HOST="${PICKLEBALL_BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${PICKLEBALL_BACKEND_PORT:-8000}"
FRONTEND_HOST="${PICKLEBALL_FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${PICKLEBALL_FRONTEND_PORT:-5173}"
PYTHON_BIN="${PICKLEBALL_PYTHON:-$BACKEND_DIR/.venv/bin/python}"
[[ "$PYTHON_BIN" = /* ]] || PYTHON_BIN="$PWD/$PYTHON_BIN"
VITE_BIN="$REPO_ROOT/node_modules/.bin/vite"

RTMPOSE_CONFIG_DEFAULT="$REPO_ROOT/models/rtmpose/configs/body_2d_keypoint/rtmpose/body8/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py"
RTMPOSE_CHECKPOINT_DEFAULT="$REPO_ROOT/models/rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth"

BACKEND_PID_FILE="$PID_DIR/backend.pid"
WORKER_PID_FILE="$PID_DIR/analysis-worker.pid"
FRONTEND_PID_FILE="$PID_DIR/frontend.pid"
BACKEND_LOG="$LOG_DIR/backend.log"
WORKER_LOG="$LOG_DIR/analysis-worker.log"
FRONTEND_LOG="$LOG_DIR/frontend.log"

say() {
  printf '%s\n' "$*"
}

die() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

pid_is_running() {
  local pid="$1"
  local err

  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
  err="$(/bin/kill -0 "$pid" 2>&1)" && return 0
  [[ "$err" == *"Operation not permitted"* ]]
}

read_pid_file() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] || return 1
  tr -d '[:space:]' < "$pid_file"
}

ensure_no_recorded_process() {
  local name="$1"
  local pid_file="$2"
  local pid

  if [[ ! -f "$pid_file" ]]; then
    return
  fi

  pid="$(read_pid_file "$pid_file" || true)"
  if pid_is_running "$pid"; then
    die "上次启动的${name}（pid $pid）还在运行，但网站没有正常响应。请先双击 stop-pickleball.command 停止，再启动。"
  fi

  rm -f "$pid_file"
}

tail_log() {
  local log_file="$1"
  [[ -f "$log_file" ]] || return
  say ""
  say "日志末尾（$log_file）"
  tail -n 40 "$log_file" || true
}

process_from_file_is_running() {
  local pid_file="$1"
  local pid

  pid="$(read_pid_file "$pid_file" || true)"
  pid_is_running "$pid"
}

wait_for_url() {
  local name="$1"
  local url="$2"
  local pid_file="$3"
  local log_file="$4"
  local timeout="${5:-60}"
  local deadline=$((SECONDS + timeout))
  local remaining request_time http_code

  while (( SECONDS < deadline )); do
    remaining=$((deadline - SECONDS))
    request_time="$remaining"
    if (( request_time > 3 )); then
      request_time=3
    fi
    if http_code="$(curl --noproxy '*' -fsS --max-time "$request_time" -o /dev/null -w '%{http_code}' "$url" 2>/dev/null)" \
      && [[ "$http_code" == "200" ]]; then
      say "${name}已就绪（$url）"
      return 0
    fi

    if ! process_from_file_is_running "$pid_file"; then
      say "${name}进程在就绪前退出。"
      tail_log "$log_file"
      return 1
    fi

    if (( SECONDS < deadline )); then
      sleep 1
    fi
  done

  say "${name}在 $timeout 秒内未就绪（$url）。"
  tail_log "$log_file"
  return 1
}

wait_for_process() {
  local name="$1"
  local pid_file="$2"
  local log_file="$3"

  for _ in $(seq 1 20); do
    if process_from_file_is_running "$pid_file"; then
      say "${name}正在运行"
      return 0
    fi
    sleep 0.25
  done

  say "${name}在启动期间退出。"
  tail_log "$log_file"
  return 1
}

cleanup_started_processes() {
  "$SCRIPT_DIR/stop-local-runtime.sh" >/dev/null 2>&1 || true
}

open_browser() {
  case "${PICKLEBALL_OPEN_BROWSER:-}" in
    1|true|yes)
      if [[ "$(uname -s)" == "Darwin" ]]; then
        open "http://localhost:$FRONTEND_PORT" >/dev/null 2>&1 || true
      fi
      ;;
  esac
}

command -v lsof >/dev/null 2>&1 || die "找不到 lsof。请检查 macOS 系统工具和 PATH，再重试。"
command -v curl >/dev/null 2>&1 || die "找不到 curl。请检查 macOS 系统工具和 PATH，再重试。"
[[ -x "$PYTHON_BIN" ]] || die "没有找到后端 Python 环境（backend/.venv）。请先双击 install-pickleball.command 安装依赖。"
command -v node >/dev/null 2>&1 || die "找不到 Node.js。请先双击 install-pickleball.command 安装依赖。"
[[ -x "$VITE_BIN" ]] || die "前端依赖还没装。请先双击 install-pickleball.command 安装依赖。"

PICKLEBALL_ENABLE_POSE_INFERENCE="${PICKLEBALL_ENABLE_POSE_INFERENCE:-false}"
PICKLEBALL_ANALYSIS_WORKER_MODE="${PICKLEBALL_ANALYSIS_WORKER_MODE:-external}"
PICKLEBALL_RTMPOSE_CONFIG_PATH="${PICKLEBALL_RTMPOSE_CONFIG_PATH:-$RTMPOSE_CONFIG_DEFAULT}"
PICKLEBALL_RTMPOSE_CHECKPOINT_PATH="${PICKLEBALL_RTMPOSE_CHECKPOINT_PATH:-$RTMPOSE_CHECKPOINT_DEFAULT}"
TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="${TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD:-1}"
# Browser requests stay same-origin; only the Vite server knows the API origin/token.
VITE_ANALYSIS_API_URL="/__analysis_api"
PICKLEBALL_API_PROXY_TARGET="http://127.0.0.1:$BACKEND_PORT"
for bind_host in "$BACKEND_HOST" "$FRONTEND_HOST"; do
  [[ "$bind_host" == "127.0.0.1" || "$bind_host" == "localhost" ]] || die "本机运行仅支持监听 127.0.0.1 或 localhost。"
done
PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED="${PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED:-true}"
PICKLEBALL_AUTH_DISABLED="${PICKLEBALL_AUTH_DISABLED:-false}"

PICKLEBALL_COURT_LINE_MODEL_PATH="${PICKLEBALL_COURT_LINE_MODEL_PATH:-}"
PICKLEBALL_ENABLE_PROJECTION_DEBUG_JSONL="${PICKLEBALL_ENABLE_PROJECTION_DEBUG_JSONL:-false}"
PICKLEBALL_ENABLE_PROJECTION_DEBUG_OVERLAY="${PICKLEBALL_ENABLE_PROJECTION_DEBUG_OVERLAY:-false}"
PICKLEBALL_MAX_UPLOAD_BYTES="${PICKLEBALL_MAX_UPLOAD_BYTES:-$((20 * 1024 * 1024 * 1024))}"
PICKLEBALL_MODEL_DIR="${PICKLEBALL_MODEL_DIR:-$REPO_ROOT/models}"
PICKLEBALL_DEFAULT_DETECTOR_MODEL="${PICKLEBALL_DEFAULT_DETECTOR_MODEL:-yolo11n.pt}"
PICKLEBALL_MATCH_STATE_CANDIDATE_DIR="${PICKLEBALL_MATCH_STATE_CANDIDATE_DIR:-$REPO_ROOT/data/match_state_candidates}"
PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR="${PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR:-$REPO_ROOT/models/match_state}"
PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE="${PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE:-match_default}"
PICKLEBALL_MATCH_STATE_SEGMENTATION_BATCH_SIZE="${PICKLEBALL_MATCH_STATE_SEGMENTATION_BATCH_SIZE:-8}"
# CORS 白名单：默认允许 localhost / 127.0.0.1，并自动把本机局域网 IP 加进去，
# 否则通过局域网 IP 访问前端时浏览器预检被拒（表现为 fetch "Failed to fetch"）。
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
CORS_DEFAULT="http://localhost:$FRONTEND_PORT,http://127.0.0.1:$FRONTEND_PORT"
if [[ -n "$LAN_IP" ]]; then
  CORS_DEFAULT="$CORS_DEFAULT,http://$LAN_IP:$FRONTEND_PORT"
fi
PICKLEBALL_CORS_ORIGINS="${PICKLEBALL_CORS_ORIGINS:-$CORS_DEFAULT}"

# 使用实际启动路径和端口，停止脚本也会继承这些值。
export PICKLEBALL_RUNTIME_DIR="$RUNTIME_DIR"
export PICKLEBALL_PYTHON="$PYTHON_BIN"
export PICKLEBALL_BACKEND_PORT="$BACKEND_PORT" PICKLEBALL_FRONTEND_PORT="$FRONTEND_PORT"
export PICKLEBALL_MODEL_DIR PICKLEBALL_DEFAULT_DETECTOR_MODEL PICKLEBALL_ENABLE_POSE_INFERENCE
export PICKLEBALL_RTMPOSE_CONFIG_PATH PICKLEBALL_RTMPOSE_CHECKPOINT_PATH PICKLEBALL_COURT_LINE_MODEL_PATH
export PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE

preflight_status=0
"$PYTHON_BIN" "$SCRIPT_DIR/pickleball_doctor.py" --mode start --repo-root "$REPO_ROOT" \
  --decisions-file "$RUNTIME_DIR/preflight.env" || preflight_status=$?
case "$preflight_status" in
  0) source "$RUNTIME_DIR/preflight.env" ;;
  3)
    say "瞬境已经在运行：http://localhost:$FRONTEND_PORT"
    open_browser
    exit 0
    ;;
  1) die "自检发现需要先处理的问题（见上方 [错误]），这次没有启动。" ;;
  *) die "自检脚本出错（退出码 $preflight_status），这次没有启动。" ;;
esac

# 后端配置接受 1/true/yes；把自检支持的 on 同义词转换为后端接受的形式。
case "$PICKLEBALL_ENABLE_MODEL_INFERENCE" in
  [Oo][Nn]) PICKLEBALL_ENABLE_MODEL_INFERENCE=true ;;
esac

mkdir -p "$PID_DIR" "$LOG_DIR" "$RUNTIME_DIR/matplotlib"
ensure_no_recorded_process "后端" "$BACKEND_PID_FILE"
ensure_no_recorded_process "分析 Worker" "$WORKER_PID_FILE"
ensure_no_recorded_process "前端" "$FRONTEND_PID_FILE"

unset VITE_PICKLEBALL_API_TOKEN
if [[ -z "${PICKLEBALL_API_TOKEN:-}" ]]; then
  PICKLEBALL_API_TOKEN="$("$PYTHON_BIN" -c 'import secrets; print(secrets.token_urlsafe(32))')"
fi

: > "$BACKEND_LOG"
: > "$WORKER_LOG"
: > "$FRONTEND_LOG"

say "正在启动瞬境…"
say "日志：$LOG_DIR"
if [[ "$PICKLEBALL_AUTH_DISABLED" == "true" || "$PICKLEBALL_AUTH_DISABLED" == "1" || "$PICKLEBALL_AUTH_DISABLED" == "yes" || "$PICKLEBALL_AUTH_DISABLED" == "on" ]]; then
  say "API Bearer 鉴权：已显式关闭"
else
  say "API Bearer 鉴权：已开启"
fi
say "分析 Worker 模式：$PICKLEBALL_ANALYSIS_WORKER_MODE"
say "场地线模型：$PICKLEBALL_COURT_LINE_MODEL_PATH"
say "场地线设备：$PICKLEBALL_COURT_LINE_DEVICE"
say "RTMPose 设备：$PICKLEBALL_RTMPOSE_DEVICE"
say "比赛状态模型包：$PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR"
say "比赛状态模型开关：$PICKLEBALL_MATCH_STATE_SEGMENTATION_ENABLED"
say "比赛状态模型设备：$PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE"

(
  cd "$BACKEND_DIR"
  export MPLCONFIGDIR="${MPLCONFIGDIR:-$RUNTIME_DIR/matplotlib}"
  # 后端 /api/analysis/jobs/{id}/logs 按此变量定位日志目录。缺失时它退回
  # Path(__file__).parents[3]/.runtime，导致日志写在自定义目录而 API 读默认
  # 目录，GET .../logs 恒返回 no_matching_log_lines（排障能力静默失效）。
  export PICKLEBALL_RUNTIME_DIR="$RUNTIME_DIR"
  export PICKLEBALL_LOCAL_DOCS=true
  export PICKLEBALL_API_TOKEN
  export PICKLEBALL_AUTH_DISABLED
  export PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED
  export PICKLEBALL_ENABLE_MODEL_INFERENCE
  export PICKLEBALL_ENABLE_POSE_INFERENCE
  export PICKLEBALL_ANALYSIS_WORKER_MODE
  # API reload must never create an in-process analysis worker.
  export PICKLEBALL_ENABLE_JOB_WORKER=false
  export PICKLEBALL_ENABLE_PROJECTION_DEBUG_JSONL
  export PICKLEBALL_ENABLE_PROJECTION_DEBUG_OVERLAY
  export PICKLEBALL_MAX_UPLOAD_BYTES
  export PICKLEBALL_MODEL_DIR
  export PICKLEBALL_DEFAULT_DETECTOR_MODEL
  export PICKLEBALL_MATCH_STATE_CANDIDATE_DIR
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_BATCH_SIZE
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_ENABLED
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE
  export PICKLEBALL_COURT_LINE_MODEL_PATH
  export PICKLEBALL_COURT_LINE_DEVICE
  export PICKLEBALL_RTMPOSE_CONFIG_PATH
  export PICKLEBALL_RTMPOSE_CHECKPOINT_PATH
  export PICKLEBALL_RTMPOSE_DEVICE
  export PICKLEBALL_COURT_VIEW_MATCH_THRESHOLD="${PICKLEBALL_COURT_VIEW_MATCH_THRESHOLD:-0.5}"
  export PICKLEBALL_CORS_ORIGINS
  export TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD
  exec "$PYTHON_BIN" -m uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" --reload --reload-exclude "data/*" --reload-exclude ".venv/*" --reload-exclude "yolo11n.pt"
) > "$BACKEND_LOG" 2>&1 &
echo "$!" > "$BACKEND_PID_FILE"

(
  cd "$BACKEND_DIR"
  export MPLCONFIGDIR="${MPLCONFIGDIR:-$RUNTIME_DIR/matplotlib}"
  # 后端 /api/analysis/jobs/{id}/logs 按此变量定位日志目录。缺失时它退回
  # Path(__file__).parents[3]/.runtime，导致日志写在自定义目录而 API 读默认
  # 目录，GET .../logs 恒返回 no_matching_log_lines（排障能力静默失效）。
  export PICKLEBALL_RUNTIME_DIR="$RUNTIME_DIR"
  export PICKLEBALL_LOCAL_DOCS=true
  export PICKLEBALL_API_TOKEN
  export PICKLEBALL_AUTH_DISABLED
  export PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED
  export PICKLEBALL_ENABLE_MODEL_INFERENCE
  export PICKLEBALL_ENABLE_POSE_INFERENCE
  export PICKLEBALL_ANALYSIS_WORKER_MODE
  export PICKLEBALL_ENABLE_JOB_WORKER=true
  export PICKLEBALL_ENABLE_PROJECTION_DEBUG_JSONL
  export PICKLEBALL_ENABLE_PROJECTION_DEBUG_OVERLAY
  export PICKLEBALL_MAX_UPLOAD_BYTES
  export PICKLEBALL_MODEL_DIR
  export PICKLEBALL_DEFAULT_DETECTOR_MODEL
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_PACKAGE_DIR
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_REQUIRED_PROFILE
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_BATCH_SIZE
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_ENABLED
  export PICKLEBALL_MATCH_STATE_SEGMENTATION_DEVICE
  export PICKLEBALL_COURT_LINE_MODEL_PATH
  export PICKLEBALL_COURT_LINE_DEVICE
  export PICKLEBALL_RTMPOSE_CONFIG_PATH
  export PICKLEBALL_RTMPOSE_CHECKPOINT_PATH
  export PICKLEBALL_RTMPOSE_DEVICE
  export PICKLEBALL_COURT_VIEW_MATCH_THRESHOLD="${PICKLEBALL_COURT_VIEW_MATCH_THRESHOLD:-0.5}"
  export PICKLEBALL_CORS_ORIGINS
  export TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD
  exec "$PYTHON_BIN" -m app.analysis_worker
) > "$WORKER_LOG" 2>&1 &
echo "$!" > "$WORKER_PID_FILE"

(
  cd "$REPO_ROOT"
  export VITE_ANALYSIS_API_URL
  export PICKLEBALL_API_TOKEN PICKLEBALL_API_PROXY_TARGET PICKLEBALL_AUTH_DISABLED
  exec "$VITE_BIN" --host "$FRONTEND_HOST" --port "$FRONTEND_PORT" --strictPort
) > "$FRONTEND_LOG" 2>&1 &
echo "$!" > "$FRONTEND_PID_FILE"

if ! wait_for_url "后端" "http://127.0.0.1:$BACKEND_PORT/health" "$BACKEND_PID_FILE" "$BACKEND_LOG"; then
  cleanup_started_processes
  exit 1
fi

if ! wait_for_process "分析 Worker" "$WORKER_PID_FILE" "$WORKER_LOG"; then
  cleanup_started_processes
  exit 1
fi

if ! wait_for_url "前端" "http://127.0.0.1:$FRONTEND_PORT/" "$FRONTEND_PID_FILE" "$FRONTEND_LOG"; then
  cleanup_started_processes
  exit 1
fi

if ! wait_for_url "前端代理" "http://127.0.0.1:$FRONTEND_PORT/__analysis_api/health" "$FRONTEND_PID_FILE" "$FRONTEND_LOG" 15; then
  say "前端到后端的代理不通。请查看前端日志：$FRONTEND_LOG"
  cleanup_started_processes
  exit 1
fi

if ! process_from_file_is_running "$WORKER_PID_FILE"; then
  say "分析 Worker 在启动期间退出。请查看日志：$WORKER_LOG"
  tail_log "$WORKER_LOG"
  cleanup_started_processes
  exit 1
fi

say ""
say "启动完成。"
say "打开：http://localhost:$FRONTEND_PORT"
say "后端：http://localhost:$BACKEND_PORT"
say "日志：$LOG_DIR"
if [[ "$PICKLEBALL_PREFLIGHT_WARNINGS" != "0" ]]; then
  say "自检提醒：$PICKLEBALL_PREFLIGHT_WARNINGS 项（见上方 [提醒]）"
fi
say "停止：双击 stop-pickleball.command，或运行 npm run app:stop"
open_browser
