# Pickleball Vision Backend

This FastAPI backend is the product and research foundation for fixed-camera pickleball video analysis. It keeps an explicit metadata-only demo path for local presentation, but the primary flow is durable real-video analysis: upload a match, calibrate the court, enqueue an analysis job, run the worker-backed pipeline, and preserve execution records that can support product debugging and research output. A real frontend request failure remains visible to the user and is never converted into a completed demo job.

The backend is intentionally local-first. It uses a lightweight durable job store and local worker runtime before introducing external infrastructure such as Redis, Celery, or distributed GPU scheduling.

## Tech Stack

- Python 3.11（基础验证基线）
- FastAPI and Pydantic
- NumPy, Pandas, OpenCV
- Ultralytics YOLO for person-box overlays in real uploaded-video jobs
- Optional multi-target detector boundary for future player-focused model adapters
- Optional MMPose/RTMPose runtime for skeleton overlays
- Local job orchestration with durable JSON records, worker execution, cancellation, and idempotent job submission
- pytest for unit tests

## Install

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

For editable package installs:

```bash
pip install -e ".[dev]"
```

For true RTMPose skeleton validation, use the Python 3.11 environment and install
the optional pose runtime after the base backend dependencies. Choose the
PyTorch package that matches your machine first, then install MMCV with MIM so
the wheel matches your PyTorch/CUDA platform:

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev,vision,pose]"
python -m pip install openmim
python -m mim install "mmcv>=2.0.1,<2.2.0"
```

On CPU-only machines set `PICKLEBALL_RTMPOSE_DEVICE=cpu`. On compatible
NVIDIA/CUDA machines use a device such as `cuda:0` after confirming PyTorch can
see CUDA:

```bash
python - <<'PY'
import torch
print(torch.__version__)
print(torch.cuda.is_available())
print(torch.version.cuda)
PY
```

## Run

For daily local development, start the model-free base backend, worker and
frontend with one command from the repository root:

```bash
npm run app:start
```

This starts the API at `http://localhost:8000`, the frontend at
`http://localhost:5173`, writes logs to `.runtime/logs/`, and records process
IDs under `.runtime/pids/` so the matching stop command can shut them down:

```bash
npm run app:stop
```

On macOS, you can also double-click `start-pickleball.command` and
`stop-pickleball.command` in the repository root. The services started by
`start-pickleball.command` are detached from its Terminal window, so closing
that window leaves the site running; use `stop-pickleball.command` to stop it.

The local startup script generates a fresh `PICKLEBALL_API_TOKEN` when one is
not supplied and passes it only to the API, worker, and Vite server process.
Both listeners bind to loopback. Browser JSON and native media requests use the
same-origin `/__analysis_api` proxy, including local production preview.
For manual startup, set the same server-only token in both terminals:

```bash
export PICKLEBALL_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

Every API route (including `/calibration/*`) requires
`Authorization: Bearer $PICKLEBALL_API_TOKEN`; `/health` stays public.
`/docs`, `/openapi.json`, and `/redoc` are disabled by default. The local launcher
sets `PICKLEBALL_LOCAL_DOCS=true`; these endpoints then accept loopback peers with
a localhost/loopback Host only. Keep this option disabled in remote deployments.
Missing tokens prevent
startup. `PICKLEBALL_AUTH_DISABLED=true` is reserved for isolated development
and test environments with no token configured. A configured token takes precedence.
Never put secrets in `VITE_*` variables. The local proxy rejects LAN/public
bindings and foreign browser origins; remote hosting needs a separate deployment
and session-authentication design. Per-job log reads are disabled by default and can be
enabled with `PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED=true`.

The startup command leaves model inference disabled by default. Set model flags
explicitly after installing optional dependencies and placing trusted local
weights; the script preflights those files before starting any process.

For manual backend-only debugging, run:

```bash
PICKLEBALL_API_TOKEN="$PICKLEBALL_API_TOKEN" uvicorn app.main:app --reload
```

The frontend can use:

```bash
PICKLEBALL_API_PROXY_TARGET=http://127.0.0.1:8000 \
PICKLEBALL_API_TOKEN="$PICKLEBALL_API_TOKEN" npm run dev
```

厨房线到位率的产物计算和卡片发布是两个独立开关：

```bash
# 后端不计算 kitchen-arrival.v1（会写出 skipped artifact）
PICKLEBALL_KITCHEN_ARRIVAL_ENABLED=false
# 保留后端产物，但不在分析页加载/展示卡片
PICKLEBALL_KITCHEN_ARRIVAL_CARD_ENABLED=false
# 仅前端构建侧停用卡片（默认 true）
VITE_KITCHEN_ARRIVAL_CARD_ENABLED=false
```

YOLO person detection is opt-in for calibrated uploaded videos. The model-free
path is the default; the explicit switch remains:

```bash
PICKLEBALL_ENABLE_MODEL_INFERENCE=false uvicorn app.main:app --reload
```

Real-video overlay sampling defaults to `PICKLEBALL_OVERLAY_FRAME_STRIDE=2`, which
produces 30 overlay samples per second for 60fps footage. This is the recommended
product-review setting for smooth person boxes and skeletons. For slower machines,
use `PICKLEBALL_OVERLAY_FRAME_STRIDE=3` or `5`; for maximum fidelity use `1` and
expect substantially higher YOLO/RTMPose processing cost.

Analysis jobs can include `metadata.sourceFps`, the user-confirmed source video
frame rate. The pipeline resolves one `effective_fps` for all time-sensitive
calculation: user-confirmed FPS first, video metadata FPS second, and 30fps as the
fallback. Tracking timestamps, identity buffers, ball stationary windows, bounce
event gaps, and overlay timing all derive from that value. New seconds-based
settings such as `PICKLEBALL_PLAYER_IDENTITY_LOST_BUFFER_SECONDS` and
`PICKLEBALL_BALL_STATIONARY_BLACKLIST_SECONDS` take precedence over legacy
frame-count settings.

## Job Orchestration

Real analysis jobs are persisted before execution and then claimed by a local worker.
The public API creates, lists, reads, cancels, and deletes jobs; heavy model work runs
behind the worker boundary.

Canonical lifecycle:

```text
queued -> running -> succeeded
                 \-> failed
                 \-> canceled
                 \-> interrupted
```

`interrupted` 表示控制面在 heartbeat 超时或服务启动恢复时确认 Worker 已失联，
不是 API 网络错误。任务摘要会保留最后阶段、最后进度、最后 heartbeat、Worker run ID
和稳定的 `interruptionCode`；此状态是终态，普通进度更新不会把它改回 `running`。

分析任务控制面位于 SQLite（默认 `data/analysis_control.sqlite3`），可被 API 与独立
Worker 跨进程安全读写；历史 `data/outputs/jobs/*.json` 会按 job ID 一次性导入，且不会
覆盖已经存在的控制面记录。

For frontend compatibility, API summaries still expose display statuses such as
`queued`, `processing`, `completed`, `failed`, and `canceled`, plus a
`canonicalStatus` field for the strict state machine.

Each stage record can include:

- start/end timestamps and duration
- progress percentage
- stable error code
- user-facing public message
- internal diagnostic message stored for engineers, not shown directly in UI
- retry count and structured counters such as processed frames or detections

Useful runtime settings:

```bash
PICKLEBALL_ENABLE_JOB_WORKER=true
PICKLEBALL_ANALYSIS_WORKER_MODE=external
PICKLEBALL_ANALYSIS_WORKER_HEARTBEAT_INTERVAL_SECONDS=5
PICKLEBALL_ANALYSIS_WORKER_HEARTBEAT_TIMEOUT_SECONDS=30
PICKLEBALL_ANALYSIS_WORKER_POLL_INTERVAL_SECONDS=0.5
PICKLEBALL_ANALYSIS_WORKER_SHUTDOWN_GRACE_SECONDS=10
PICKLEBALL_MAX_CPU_JOBS=1
PICKLEBALL_ENABLE_GPU_JOBS=false
PICKLEBALL_MAX_GPU_JOBS=1
PICKLEBALL_JOB_STAGE_TIMEOUT_SECONDS=0
PICKLEBALL_JOB_MAX_RETRIES=1
```

Default local behavior is conservative: one heavy analysis job at a time. This
prevents one long video or model-heavy run from overwhelming the local service.

For local development, use `npm run app:start` and `npm run app:stop`. The start script
keeps API, analysis-worker, and frontend PID files/logs separate under `.runtime/`. The API
is started with `PICKLEBALL_ENABLE_JOB_WORKER=false`; the worker is started with `true` and
`python -m app.analysis_worker`, so Uvicorn hot reload cannot kill an in-flight analysis.
Stop sends SIGTERM to the Worker first and waits up to the configured grace period before
forcing shutdown. If a Worker is killed, inspect `.runtime/logs/analysis-worker.log`, then
query the job again after the heartbeat timeout; a durable `interrupted` task can be safely
re-analyzed without treating a frontend fetch failure as task loss.

Duplicate real-analysis submissions are detected through input/config signatures
covering video reference, calibration reference, frame stride/options, analysis mode,
and model/runtime configuration. Submit `requestNewVersion: true` to intentionally
create a new version for the same input.

RTMPose skeleton overlays are enabled for real calibrated jobs when local
MMPose/RTMPose runtime dependencies and model assets are configured. The backend
auto-discovers the repository-local asset layout from `../models/rtmpose/`; set
`PICKLEBALL_ENABLE_POSE_INFERENCE=false` to force tracking-only analysis on
slower machines.

```bash
PICKLEBALL_RTMPOSE_CONFIG_PATH=../models/rtmpose/configs/body_2d_keypoint/rtmpose/body8/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py \
PICKLEBALL_RTMPOSE_CHECKPOINT_PATH=../models/rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth \
PICKLEBALL_RTMPOSE_DEVICE=cpu \
uvicorn app.main:app --reload
```

The shorter `RTMPOSE_CONFIG_PATH`, `RTMPOSE_CHECKPOINT_PATH`, and
`RTMPOSE_DEVICE` aliases are also accepted when the project-prefixed variables
are not set.

Validate the RTMPose runtime before running a full video job:

```bash
cd backend
python scripts/validate_rtmpose.py --check-only
python scripts/validate_rtmpose.py \
  --config ../models/rtmpose/configs/body_2d_keypoint/rtmpose/body8/rtmpose-m_8xb512-700e_body8-halpe26-256x192.py \
  --checkpoint ../models/rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth \
  --device cpu \
  --bbox 40,24,152,232
```

The RTMPose adapter automatically applies `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`
for the duration of trusted local checkpoint initialization and restores the
previous process value afterward. This covers direct Uvicorn launches and the
validation script; the startup script may still export the variable as an
outer safeguard. Only use this compatibility mode with checkpoint files from a
trusted source because older PyTorch checkpoint formats can execute code while
being deserialized.

Renderable video overlays use primary-player filtering rather than strict
court-line filtering, so athletes remain visible when they step outside the
baseline or sideline. Tune these values when a scene has extra people:

```bash
PICKLEBALL_PRIMARY_PLAYER_MIN_CONFIDENCE=0.65
PICKLEBALL_PRIMARY_PLAYER_MAX_SUBJECTS=4
PICKLEBALL_PRIMARY_PLAYER_COURT_MARGIN_FT=12
```

Ball and paddle detection are intentionally out of scope for the active MVP.
The current pipeline exposes source video, person/tracking overlays, optional
pose overlays, projected player tracks, and movement metrics only. Historical
ball overlay files may still be removed by task deletion, but new jobs do not
generate or expose ball overlay artifacts.

## Action Classification Dataset Export

For machine-learning action classification experiments, use the offline exporter
to turn uploaded or local match videos into target-player crop clips. This path
is separate from the product analysis job flow and is intended for dataset
building and visual QA.

Recommended first pass:

```bash
cd backend
python scripts/export_action_classification_dataset.py ../data/uploads/video.mp4 \
  --output-root ../datasets/action-classification-processed \
  --label forehand \
  --target-fps 20 \
  --roi 0.02,0.30,0.98,0.98 \
  --detector-confidence 0.5 \
  --selection-strategy largest \
  --bbox-expand-scale 1.4 \
  --clip-length 16 \
  --clip-stride 16
```

The exporter writes JPEG frames under
`<output-root>/<label>/<video-stem>_clipNNNN/` and a root `manifest.json` with
source frame numbers, timestamps, ROI coordinates, selected person boxes, crop
boxes, preprocessing settings, and error diagnostics. CLAHE light enhancement is
enabled by default; add `--disable-clahe` for an unenhanced baseline, or
`--denoise` for a light `3x3` GaussianBlur experiment.

## API Surface

- `GET /health`
- `POST /api/videos/upload`
- `GET /api/videos/{video_id}`
- `POST /api/calibrations`
- `GET /api/calibrations/{calibration_id}`
- `POST /api/calibrations/project`
- `POST /api/analysis/jobs`
- `GET /api/analysis/jobs`
- `GET /api/analysis/jobs/{job_id}`
- `POST /api/analysis/jobs/{job_id}/cancel`
- `DELETE /api/analysis/jobs/{job_id}`
- `POST /api/analysis/jobs/delete`
- `GET /api/analysis/jobs/{job_id}/result`
- `GET /api/analysis/jobs/{job_id}/report`
- `GET /api/analysis/jobs/{job_id}/artifacts/{artifact_name}` for generated JSON/video artifacts; known but missing artifacts return `404`
- `GET /api/analysis/jobs/{job_id}/artifacts/tracking-overlay`
- `GET /api/analysis/jobs/{job_id}/artifacts/pose-overlay`

## Example Requests

Upload a video:

```bash
curl -H "Authorization: Bearer $PICKLEBALL_API_TOKEN" \
  -F "file=@sample.mp4" http://localhost:8000/api/videos/upload
```

Create a manual calibration:

```bash
curl -X POST http://localhost:8000/api/calibrations \
  -H "Authorization: Bearer $PICKLEBALL_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "video_id": "video-example",
    "keypoints": [
      {"name": "near_left", "image": {"x": 100, "y": 900}, "court": {"x": 0, "y": 0}},
      {"name": "near_right", "image": {"x": 900, "y": 900}, "court": {"x": 20, "y": 0}},
      {"name": "far_right", "image": {"x": 760, "y": 120}, "court": {"x": 20, "y": 44}},
      {"name": "far_left", "image": {"x": 240, "y": 120}, "court": {"x": 0, "y": 44}}
    ]
  }'
```

Create a metadata-only demo job:

This endpoint is for explicit developer/demo requests only. A real upload or
pipeline request must include `videoId`; missing backend/API responses are not
replaced by this demo payload in the frontend.

```bash
curl -X POST http://localhost:8000/api/analysis/jobs \
  -H "Authorization: Bearer $PICKLEBALL_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "metadata": {
      "fileName": "demo.mp4",
      "fileSize": 1234,
      "sourceFps": 30,
      "matchTitle": "MVP Test Match",
      "venue": "Test Court",
      "matchDate": "2026-05-07",
      "matchFormat": "doubles",
      "cameraAngle": "elevated",
      "athleteLabel": "Player A",
      "level": "MVP"
    }
  }'
```

Create a pipeline-backed job by including `videoId` and optional `calibrationId`:

```bash
curl -X POST http://localhost:8000/api/analysis/jobs \
  -H "Authorization: Bearer $PICKLEBALL_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "videoId": "video-example",
    "calibrationId": "calib-example",
    "metadata": {
      "fileName": "demo.mp4",
      "fileSize": 1234,
      "sourceFps": 60,
      "matchTitle": "Pipeline MVP Match",
      "venue": "Test Court",
      "matchDate": "2026-05-07",
      "matchFormat": "doubles",
      "cameraAngle": "elevated",
      "athleteLabel": "Player A",
      "level": "MVP"
    }
}'
```

Cancel a queued or running job:

```bash
curl -X POST http://localhost:8000/api/analysis/jobs/job-example/cancel \
  -H "Authorization: Bearer $PICKLEBALL_API_TOKEN"
```

## Algorithm Modules

- `app/vision/courtvision_calibration_engine/`: standard court geometry, homography, manual calibration, overlay boundary
- `app/vision/detectors/`: lightweight detector adapter boundaries, including normalized multi-target fixtures
- `app/vision/player_tracking_engine/`: person detector interface, simple tracker, footpoint estimator, player projector
- `app/vision/pickleball_performance_engine/`: distance, speed, kitchen dwell, doubles spacing, heatmap metrics
- `app/services/job_orchestration.py`: durable job store, local queue selector, worker runtime, cancellation token, idempotency signatures
- `app/services/analysis_pipeline.py`: MVP orchestration and JSON result generation

The MVP intentionally avoids ball tracking, hit events, rally segmentation, shot
classification, and tactical semantics. YOLO and tracker integrations can
replace the current interfaces later while preserving player movement metrics.

## Storage

Runtime artifacts live under `backend/data/`:

- `app.sqlite3`: local SQLite database for business metadata such as Field Sessions and future capture relationships
- `uploads/`: uploaded videos
- `outputs/jobs/`: durable job records with state, timestamps, signatures, and stage telemetry
- `outputs/`: JSON results, reports, overlays, and future visualized videos
- `calibrations/`: manual calibration JSON files
- `tmp/`: temporary frames and intermediate files

SQLite stores lightweight business metadata and relationships. Videos, calibration JSON, analysis JSON/JSONL, images, reports, and overlay videos remain filesystem artifacts and should not be embedded in the database. Override the database location with `PICKLEBALL_DATABASE_PATH` when running isolated tests or alternate local environments.

The FastAPI lifespan initializes the database, starts the analysis worker,
recovers zombie jobs, then cleans stale camera leases and orphan recordings in
that order. Shutdown stops the worker. Tests use pytest temporary directories
for the database, uploads, outputs, recordings, and model discovery; they do
not use the default `backend/data/app.sqlite3`.

Ball detection is enabled by configuration by default, but its model is
auto-discovered from the repository model layout. If the model or runtime is
missing, the pipeline records an `unavailable` or `failed` artifact state and
does not synthesize ball data. Set `PICKLEBALL_ENABLE_BALL_DETECTION=false` to
skip the capability explicitly.

These generated files are ignored by git. Model weights should live in the repo-level `models/` directory and are also ignored.

## Research Records

Every completed or failed real job should be useful beyond the product UI. The
durable job record links input video/calibration references, configuration signature,
model/runtime availability, per-stage timing, error codes, and output artifacts. These
records are the basis for reproducible experiments, model comparison, court-calibration
evaluation, movement-metric validation, and later paper or report materials.

Treat each legacy artifact according to its own availability, input requirements,
and validation record. Modular observation evidence does not establish the accuracy
of downstream motion, shot, or tactical conclusions.

## 能力级局部验证（analysis-architecture-v1）

使用 `scripts/analysis_dev.py` 的 `prepare-source`、`prepare-models`、`plan`、
`run --wait` 和 `inspect`，可对指定短窗口运行人框、原始球检测或姿态，
共用既有 JobStore/Worker。CLI 和 API 使用同一 Planner；默认产品 engine
继续为 `legacy_v1`，开发请求显式选 `modular_v1`。

完整命令、双摄 PTS/同步准备、API 请求、新能力注册、缓存规则、诊断及回滚见
[开发指南](../docs/analysis-architecture-v1.md)。未来球拍/挥拍/动作/Shot/落点/语义/战术
条目当前为 planned，仅有类型骨架和扩展合同。

真实短窗口验收脚本为 `scripts/validate_modular_analysis.py`，必须指定隔离
`--output-root`；结果、媒体/模型摘要和性能限制见
[本期验收记录](../openspec/changes/archive/2026-10-17-analysis-architecture-v1/validation.md)。

## Test

```bash
cd backend
pytest
```

Tests cover court geometry, movement metrics, legacy orchestration, API behavior,
modular planning/cache/publication, cancellation/recovery, and source retention.
Fixture-based tests do not establish real model quality; run the isolated acceptance
script with actual media, PTS/sync and installed model assets separately.
