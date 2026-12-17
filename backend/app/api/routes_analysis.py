"""
分析任务接口路由（/api/analysis）

这是系统的核心业务接口。整体流程是：
前端创建"分析任务" → 后端在后台用视觉算法分析视频 →
前端通过这些接口轮询进度、读取结果和报告。

接口一览：
- POST   /jobs                          创建分析任务
- GET    /jobs                          列出所有任务
- DELETE /jobs/{job_id}                删除单个任务（含本地产物）
- POST   /jobs/delete                  批量删除任务
- GET    /jobs/{job_id}                读取任务详情/状态
- POST   /jobs/{job_id}/cancel         取消任务
- GET    /jobs/{job_id}/result         读取分析结果（未出结果则返回状态）
- GET    /jobs/{job_id}/report         读取分析报告
- GET    /jobs/{job_id}/run-trace      读取本次运行的事件轨迹（append-only JSONL）
- GET    /jobs/{job_id}/logs           按任务读取运行日志（只读、有界，可用环境变量关闭）
- GET    /jobs/{job_id}/artifacts/{name}  读取某个分析产物（overlay 等）

补充说明：当前任务的实际处理走的是 mock_analysis（模拟实现），
真实分析由 analysis_pipeline 负责编排；接口层只管接收请求、调用服务、返回数据。
"""

from __future__ import annotations

import json
import math
import os

# Literal：限定某个参数只能取固定的几个字符串值（这里用于限定 artifact 名称白名单）
# Union：表示返回值"可能是多种类型之一"
# Query：URL 查询参数
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

# 不同的响应类型：
# - FileResponse：返回一个文件（如视频/图片）
# - JSONResponse：返回 JSON 数据
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db

# 分析相关的数据模型
from app.schemas.analysis import (
    AnalysisDeleteRequest,  # 批量删除请求（含 job_ids 列表）
    AnalysisDeleteResult,  # 单个删除的结果
    AnalysisJobCreate,  # 创建任务的请求
)
from app.api.analysis_projection import (
    AnalysisRoute, PublicJob, PublicReport, PublicResult, artifact_needs_projection,
    public_artifact, public_job, public_json,
)

# 模拟分析服务：封装任务的增删查、取消、读取结果/报告等逻辑
from app.services.mock_analysis import (
    batch_delete_analysis_jobs,
    cancel_analysis_job,
    create_analysis_job,
    delete_analysis_job,
    get_mock_job,
    get_mock_report,
    get_pipeline_result,
    list_analysis_jobs,
)
from app.services.multiview_coordinator import MultiviewPreflightError
from app.services.multiview_overlay_repair import repair_persisted_multiview_overlay
from app.services.multiview_observability import (
    MultiviewObservabilityProjector,
    structured_error,
)
from app.services.analysis_run_trace import read_job_logs, read_job_run_trace, redact_public_strings
from app.services.storage_service import StorageService
from app.services.formal_segmentation_service import get_bound_formal_artifact

class DiagnosticJSONResponse(JSONResponse):
    """仅用于日志、运行轨迹及异常响应，防止回显序列化的内部记录。"""

    def render(self, content: Any) -> bytes:
        return super().render(public_json(content, diagnostic=True))


def _public_json_file(path: Path, *, overlay_job=None):
    raw = path.read_bytes()
    # 老双摄 v1 仍需尝试补齐展示视角。转义的版本号也会触发预检。
    if not artifact_needs_projection(raw) and (
        overlay_job is None or b"multiview-fused-player-overlay.v1" not in raw
    ):
        return FileResponse(path, media_type="application/json")
    data = json.loads(raw)
    if (overlay_job is not None and isinstance(data, dict)
            and data.get("schema_version") == "multiview-fused-player-overlay.v1"):
        try:
            repaired = repair_persisted_multiview_overlay(overlay_job, storage=_STORAGE)
        except (OSError, ValueError, TypeError):
            repaired = None  # 历史证据不完整时仍返回原始 v1。
        if repaired is not None:
            return JSONResponse(public_artifact(_json_compatible(repaired)))
    return JSONResponse(public_artifact(_json_compatible(data)))


def _public_detections(path: Path):
    with path.open("rb") as handle:
        for line in handle:
            if not line.strip():
                continue
            if artifact_needs_projection(line):
                data = public_artifact(_json_compatible(json.loads(line)))
                yield json.dumps(data, separators=(",", ":")).encode() + b"\n"
            else:
                yield line


# 定义路由表，前缀 /api/analysis
router = APIRouter(prefix="/api/analysis", tags=["analysis"], route_class=AnalysisRoute)
# 存储服务对象，用于定位各类分析产物（artifact）在磁盘上的路径
_STORAGE = StorageService()
_MULTIVIEW_OBSERVABILITY = MultiviewObservabilityProjector(_STORAGE)

# 运行日志读取的开关与目录：本地 runtime 默认开启；如需对外暴露可关掉。
_JOB_LOGS_ENABLED_ENV = "PICKLEBALL_ANALYSIS_JOB_LOGS_ENABLED"
_RUNTIME_DIR_ENV = "PICKLEBALL_RUNTIME_DIR"
_DEFAULT_LOG_TAIL = 200
_MAX_LOG_TAIL = 2000


def _job_logs_enabled() -> bool:
    raw = os.environ.get(_JOB_LOGS_ENABLED_ENV, "0").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _runtime_log_dir() -> Path:
    # 仍直接读环境变量而非 Settings.get_settings()：后者带 lru_cache，
    # 测试用 monkeypatch.setenv 改变量后缓存不会失效。缺省值取 Settings 的
    # runtime_dir 语义（仓库根/.runtime），但不再用 `Path(__file__).parents[N]`
    # 猜测——那种猜测在自定义运行时目录下会与启动脚本写日志的位置不一致，
    # 使本端点恒返回 no_matching_log_lines。
    override = os.environ.get(_RUNTIME_DIR_ENV)
    root = Path(override).expanduser() if override else Path.cwd() / ".runtime"
    return root / "logs"


@router.get("/jobs/{job_id}/artifacts/match-state-segmentation")
def read_formal_segmentation_artifact(job_id: str):
    """Read only the artifact bound to this Parent; never fall back to QA candidates."""
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Formal segmentation artifact unavailable")
    artifact = get_bound_formal_artifact(
        _STORAGE, job_id=job_id, capture_take_id=job.metadata.capture_take_id
    )
    if artifact is None or not job.segmentationRunId:
        raise HTTPException(status_code=404, detail="Formal segmentation artifact unavailable")
    if artifact.get("run_id") != job.segmentationRunId:
        raise HTTPException(status_code=404, detail="Formal segmentation artifact is not bound to this job")
    return public_artifact(artifact)


def _multiview_error(status_code: int, code: str, message: str, job_id: str) -> JSONResponse:
    return DiagnosticJSONResponse(status_code=status_code, content=structured_error(code, message, job_id=job_id))


def _json_compatible(value):
    """将历史产物里的非有限浮点数转换为 JSON 可传输的 null。

    少数旧版球路产物会把未知的不确定度持久化为 ``Infinity``。Python
    可以读回该值，但标准 JSON 响应不能把它发送给浏览器；未知不确定度
    的正确表示是 null，不能影响其余可用球路样本的展示。
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _json_compatible(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_compatible(item) for item in value]
    return value


def _iter_file_range(path: Path, start: int, end: int, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
    with path.open("rb") as handle:
        handle.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = handle.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _debug_video_response(path: Path, request: Request) -> StreamingResponse:
    size = path.stat().st_size
    range_header = request.headers.get("range")
    start, end = 0, max(0, size - 1)
    status_code = 200
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(size),
        "Content-Type": "video/mp4",
    }
    if range_header:
        try:
            unit, raw_range = range_header.split("=", 1)
            if unit != "bytes" or "," in raw_range:
                raise ValueError
            raw_start, raw_end = raw_range.split("-", 1)
            if raw_start:
                start = int(raw_start)
                end = int(raw_end) if raw_end else end
            else:
                suffix = int(raw_end)
                start = max(0, size - suffix)
            if start < 0 or start >= size or end < start:
                raise ValueError
            end = min(end, size - 1)
        except (ValueError, TypeError):
            return StreamingResponse(
                iter(()),
                status_code=416,
                headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
                media_type="video/mp4",
            )
        status_code = 206
        headers["Content-Length"] = str(end - start + 1)
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(
        _iter_file_range(path, start, end),
        status_code=status_code,
        headers=headers,
        media_type="video/mp4",
    )


@router.post("/jobs", response_model=PublicJob)
def create_analysis_job_route(payload: AnalysisJobCreate, db: Session = Depends(get_db)) -> PublicJob:
    """
    创建分析任务

    前端提交视频 id、标定 id、分析参数后调用本接口。
    双摄任务（analysisKind=multiview）在此创建 1 个 Parent + 2 个内部 child。
    后端会记录任务，并返回它的 id 与初始状态（如 queued 排队中）。

    `rosterConfirmation` 非空时，本接口会在签名与去重之前规划名册/回合上下文，
    去重通过后再落盘冻结名册与 `AnalysisRallyContextSnapshot`。
    """
    try:
        return public_job(create_analysis_job(payload, db=db), db)
    except MultiviewPreflightError as exc:
        return DiagnosticJSONResponse(
            status_code=400,
            content={
                "code": "multiview_preflight_failed",
                "message": str(exc),
                "issues": exc.issues,
                "diagnostics": exc.diagnostics,
            },
        )
    except ValueError as exc:
        from app.analysis_runtime.hashing import AnalysisRuntimeError
        if isinstance(exc, AnalysisRuntimeError):
            statuses = {
                "recording_source_required": 400,
                "recording_source_not_found": 404,
                "source_ownership_mismatch": 409,
                "recording_source_unavailable": 503,
                "location_unavailable": 503,
            }
            message = str(exc) if exc.code in statuses else "模块请求无法执行，请检查参数或准备状态"
            status = 409 if exc.code == "plan_preview_stale" else statuses.get(exc.code, 400)
            return DiagnosticJSONResponse(status_code=status, content=redact_public_strings({
                "code": exc.code, "message": message, "details": None if exc.code in statuses else exc.details,
            }))
        # 双摄 preflight 不通过：返回结构化失败原因（不静默退化）
        raise HTTPException(status_code=400, detail=public_json(str(exc), diagnostic=True)) from exc


@router.get("/jobs", response_model=list[PublicJob])
def list_analysis_jobs_route(
    recording_session_id: str | None = Query(default=None, alias="recording_session_id"),
    include_internal: bool = Query(default=False, alias="include_internal"),
) -> list[PublicJob]:
    """
    读取所有已知分析任务

    支持按录制 session 过滤：?recording_session_id=<sid>。
    默认只返回 visibility=public 的任务（internal child 隐藏）；include_internal=true 仅用于诊断。
    用于前端的"任务管理"页面，展示历史与当前任务列表。
    """
    jobs = list_analysis_jobs(include_internal=include_internal)
    projected = [public_job(job) for job in jobs]
    if recording_session_id is None:
        return projected
    return [item for item in projected if item["sourceStatus"] == "verified_recording"
            and item["sourceAssetRef"] and item["sourceAssetRef"]["sourceId"] == recording_session_id]


@router.delete("/jobs/{job_id}", response_model=AnalysisDeleteResult)
def delete_analysis_job_route(job_id: str) -> AnalysisDeleteResult:
    """
    删除单个分析任务及其本地产物

    会同时删除任务记录，以及它在磁盘上的分析产物（overlay、报告等文件）。
    """
    return public_json(delete_analysis_job(job_id).model_dump(mode="json"))


@router.post("/jobs/delete", response_model=list[AnalysisDeleteResult])
def delete_analysis_jobs_route(payload: AnalysisDeleteRequest) -> list[AnalysisDeleteResult]:
    """
    批量删除分析任务及其本地产物

    请求体里带一组 job_id，后端逐个删除并返回每个的删除结果。
    """
    return public_json([result.model_dump(mode="json") for result in batch_delete_analysis_jobs(payload.job_ids)])


@router.get("/jobs/{job_id}", response_model=PublicJob)
def read_analysis_job(job_id: str) -> PublicJob:
    """
    读取分析任务详情

    前端用本接口轮询任务状态（queued / processing / completed / failed），
    从而展示进度条或提示完成/失败。
    """
    job = get_mock_job(job_id)

    if job is None:
        # 任务不存在
        raise HTTPException(status_code=404, detail="Analysis job not found")

    return public_job(job)


@router.post("/jobs/{job_id}/cancel", response_model=PublicJob)
def cancel_analysis_job_route(job_id: str) -> PublicJob:
    """
    请求取消排队中或运行中的分析任务
    """
    try:
        job = cancel_analysis_job(job_id)
    except ValueError as exc:
        # 内部 Source Job 不能被用户直接取消
        raise HTTPException(status_code=403, detail=public_json(str(exc), diagnostic=True)) from exc

    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")

    return public_job(job)


@router.get("/jobs/{job_id}/result", response_model=PublicResult | PublicJob)
def read_analysis_result(job_id: str) -> PublicResult | PublicJob:
    """
    读取分析结果

    如果结果（流水线产出的指标 JSON）已经生成，就直接返回结果；
    否则返回任务当前状态，让前端据此继续等待或提示失败。
    返回值类型用 Union 表示：可能是"结果"也可能是"状态摘要"。
    """
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")

    if job.canonicalStatus == "interrupted":
        return public_job(job)

    _STORAGE.resolve_capture_job_root(job_id, job.metadata.capture_take_id, True)

    result = get_pipeline_result(job_id)
    if result is not None:
        return public_json(result.model_dump(mode="json"))

    return public_job(job)


@router.get("/jobs/{job_id}/report", response_model=PublicReport)
def read_analysis_report(job_id: str) -> PublicReport:
    """
    读取分析报告

    返回面向用户展示的分析报告（指标、训练建议等更易读的内容），
    比原始的 result JSON 更适合直接展示。
    """
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    if job.canonicalStatus == "interrupted":
        raise HTTPException(status_code=409, detail="Analysis job is interrupted and has no completed report")

    report = get_mock_report(job_id)

    if report is None:
        raise HTTPException(status_code=404, detail="Analysis report not found")

    data = report.model_dump(mode="json")
    metadata = public_job(job)["metadata"]
    for field in ("recording_session_id", "camera_slot", "capture_take_id", "videoId"):
        data["metadata"][field] = metadata.get(field)
    return public_json(data)


@router.get("/jobs/{job_id}/run-trace", response_model=None)
def read_analysis_run_trace(job_id: str) -> JSONResponse:
    """读取一次分析运行的事件轨迹（append-only JSONL 的解析结果）。

    轨迹按需读取，**不**内联进任务摘要：进度页以 1.6s / 任务列表以 5s 轮询，
    内联会让响应体积随重试次数膨胀。
    任务没有轨迹时返回 `availability=unavailable` 与明确原因，而不是用空结果冒充成功。
    """
    job = get_mock_job(job_id)
    if job is None:
        return DiagnosticJSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "Analysis job not found.", "job_id": job_id},
        )
    _STORAGE.resolve_capture_job_root(job_id, job.metadata.capture_take_id, True)
    trace_path = _STORAGE.resolve_run_trace_path(job_id)
    legacy_job = job.retryHistory == [] and job.failureEvidence is None and job.runTrace is None
    payload = read_job_run_trace(trace_path, legacy_job=legacy_job)
    return DiagnosticJSONResponse(
        {
            "job_id": job_id,
            "availability": payload["availability"],
            "reason": payload["reason"],
            "target": _STORAGE.logical_run_trace_reference(job_id, trace_path),
            "event_count": len(payload["events"]),
            "events": redact_public_strings(payload["events"]),
        }
    )


@router.get("/jobs/{job_id}/logs", response_model=None)
def read_analysis_job_logs(
    job_id: str,
    tail: int = Query(default=_DEFAULT_LOG_TAIL, ge=1, le=_MAX_LOG_TAIL),
) -> JSONResponse:
    """按任务读取运行日志（只读、有界）。

    uvicorn 访问日志行没有时间戳，Worker 日志行有；因此以任务标识子串匹配为主，
    时间窗口（领取时间 ~ 结束时间）只作用于能解析出时间戳的行。匹配不到时显式
    返回 `availability=partial` 与原因，而不是返回空列表让调用方以为「没有日志」。
    """
    job = get_mock_job(job_id)
    if job is None:
        return DiagnosticJSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "Analysis job not found.", "job_id": job_id},
        )
    if not _job_logs_enabled():
        return DiagnosticJSONResponse(
            status_code=403,
            content={
                "code": "job_logs_disabled",
                "message": "Job log reading is disabled by configuration.",
                "job_id": job_id,
            },
        )
    log_dir = _runtime_log_dir()
    payload = read_job_logs(
        log_paths=[log_dir / "backend.log", log_dir / "analysis-worker.log"],
        job_id=job_id,
        worker_run_id=job.workerRunId,
        window_start=job.claimedAt or job.startedAt or job.createdAt,
        window_end=job.finishedAt or job.updatedAt,
        max_lines=tail,
    )
    return DiagnosticJSONResponse({"job_id": job_id, **payload})


@router.get("/jobs/{job_id}/multiview/observability", response_model=None)
def read_multiview_observability(job_id: str) -> JSONResponse:
    """Return the product-level multiview observability projection."""
    job = get_mock_job(job_id)
    if job is None:
        return _multiview_error(404, "not_found", "Analysis job not found.", job_id)
    if job.analysisKind != "multiview":
        return _multiview_error(404, "not_applicable", "This analysis job is not multiview.", job_id)
    result = get_pipeline_result(job_id)
    try:
        return JSONResponse(public_artifact(_MULTIVIEW_OBSERVABILITY.project(job, result)))
    except Exception as exc:  # noqa: BLE001 - keep a stable API error DTO
        return _multiview_error(500, "projection_unavailable", str(exc), job_id)


@router.get("/jobs/{job_id}/multiview/recovery-events", response_model=None)
def read_multiview_recovery_events(
    job_id: str,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    outcome: str | None = Query(default=None),
    global_player_id: str | None = Query(default=None),
    donor_view: str | None = Query(default=None),
    target_view: str | None = Query(default=None),
    from_ms: float | None = Query(default=None, ge=0),
    to_ms: float | None = Query(default=None, ge=0),
) -> JSONResponse:
    """Return published, aggregated recovery episodes, never raw runtime ticks."""
    job = get_mock_job(job_id)
    if job is None:
        return _multiview_error(404, "not_found", "Analysis job not found.", job_id)
    if job.analysisKind != "multiview":
        return _multiview_error(404, "not_applicable", "Recovery episodes are not applicable to this job.", job_id)
    if from_ms is not None and to_ms is not None and from_ms > to_ms:
        return _multiview_error(422, "invalid_time_range", "from_ms must be less than or equal to to_ms.", job_id)
    result = get_pipeline_result(job_id)
    summary = _MULTIVIEW_OBSERVABILITY.project(job, result)
    run_id = summary.get("run_id")
    page = _MULTIVIEW_OBSERVABILITY.episodes.list_episodes(
        job=job,
        run_id=run_id,
        cursor=cursor,
        limit=limit,
        outcome=outcome,
        global_player_id=global_player_id,
        donor_view=donor_view,
        target_view=target_view,
        from_ms=from_ms,
        to_ms=to_ms,
    )
    return JSONResponse(public_artifact(page))


@router.get("/jobs/{job_id}/multiview/debug-video", response_model=None)
def read_multiview_debug_video(job_id: str, request: Request) -> StreamingResponse | JSONResponse:
    """Stream the published canonical debug MP4 with HTTP Range support."""
    job = get_mock_job(job_id)
    if job is None:
        return _multiview_error(404, "not_found", "Analysis job not found.", job_id)
    if job.analysisKind != "multiview":
        return _multiview_error(404, "not_applicable", "Debug replay is not applicable to this job.", job_id)
    summary = _MULTIVIEW_OBSERVABILITY.project(job, get_pipeline_result(job_id))
    path = _MULTIVIEW_OBSERVABILITY.resolve_debug_video(job, summary.get("run_id"))
    if path is None:
        return _multiview_error(404, "unavailable", "This task has no published canonical debug video.", job_id)
    return _debug_video_response(path, request)


@router.get("/jobs/{job_id}/multiview/players/{player_id}/display-diagnostics", response_model=None)
def read_player_display_diagnostics(
    job_id: str,
    player_id: str,
    timestamp_ms: float = Query(default=0, ge=0),
    window_ms: float = Query(default=500, ge=0),
) -> JSONResponse:
    """Return the per-player display diagnostics funnel for a time window.

    - `player_id` 仅接受 canonical `Player_N`；产物行直接按该 id 过滤（不反查 global id）。
    - 返回窗口内该球员两路 view 的漏斗行（按 canonical tick 升序）。
    - 产物不存在时返回结构化 `unavailable` + reason。
    """
    job = get_mock_job(job_id)
    if job is None:
        return _multiview_error(404, "not_found", "Analysis job not found.", job_id)
    if job.analysisKind != "multiview":
        return _multiview_error(
            404, "not_applicable", "Player display diagnostics are not applicable to this job.", job_id
        )
    if not (player_id.startswith("Player_") and player_id[len("Player_") :].isdigit()):
        return _multiview_error(422, "invalid_player_id", "player_id must be canonical Player_N.", job_id)
    payload_path = _STORAGE.player_display_diagnostics_json_path(job_id)
    if not payload_path.exists():
        # fix-multiview-player-identity D1/T1.3：产物缺失是业务状态而非资源错误，
        # 返回结构化 unavailable（HTTP 200），前端显示"诊断暂不可用"而非 404 报错。
        return DiagnosticJSONResponse(
            status_code=200,
            content=structured_error(
                "unavailable",
                "This task has no player display diagnostics artifact.",
                job_id=job_id,
            ),
        )
    try:
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _multiview_error(500, "artifact_unreadable", f"Failed to read artifact: {exc}", job_id)
    rows = payload.get("rows", []) or []
    lo, hi = timestamp_ms - window_ms / 2.0, timestamp_ms + window_ms / 2.0
    filtered = [
        row
        for row in rows
        if row.get("player_id") == player_id
        and (row.get("timestamp_ms") or 0.0) >= lo
        and (row.get("timestamp_ms") or 0.0) <= hi
    ]
    filtered.sort(key=lambda row: (row.get("timestamp_ms") or 0.0, row.get("view_id") or ""))
    # 合并 fused overlay 展示层 evidence_type（若存在）
    overlay_path = _STORAGE.fused_player_overlay_json_path(job_id)
    overlay_by_tick: dict[int, dict[str, str]] = {}
    if overlay_path.exists():
        try:
            overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
            for frame in overlay.get("frames", []) or []:
                entry: dict[str, str] = {}
                for p in frame.get("players", []) or []:
                    if p.get("player_id") == player_id:
                        entry["evidence_type"] = str(p.get("evidence_type") or "")
                        entry["bbox_source"] = str(p.get("bbox_source") or "")
                overlay_by_tick[int(frame.get("frame_index") or 0)] = entry
        except (OSError, ValueError):
            pass  # overlay 合并是可选增强，失败不影响诊断响应
    for row in filtered:
        overlay_entry = overlay_by_tick.get(int(row.get("canonical_tick") or -1))
        if overlay_entry:
            row.setdefault("overlay_evidence_type", overlay_entry.get("evidence_type"))
            row.setdefault("overlay_bbox_source", overlay_entry.get("bbox_source"))
    event_rows = []
    for event in payload.get("events", []) or []:
        if not isinstance(event, dict):
            continue
        if event.get("player_id") not in {None, player_id}:
            continue
        event_ms = float(event.get("timestamp_ms") or 0.0)
        if lo <= event_ms <= hi:
            event_rows.append(event)
    event_rows.sort(key=lambda event: (float(event.get("timestamp_ms") or 0.0), str(event.get("view_id") or "")))
    return JSONResponse(public_artifact(
        {
            "job_id": job_id,
            "player_id": player_id,
            "timestamp_ms": timestamp_ms,
            "window_ms": window_ms,
            "status": payload.get("status", "available"),
            "detail": payload.get("detail", ""),
            "rows": filtered,
            "events": event_rows,
        }
    ))


# 允许的 artifact（分析产物）名称白名单。
# 用 Literal 限定后，只有这些名字能被这个路由匹配，避免用户随意访问任意文件，更安全。
@router.get("/jobs/{job_id}/artifacts/{artifact_name}", response_model=None)
def read_analysis_artifact(
    job_id: str,
    artifact_name: Literal[
        "tracking-overlay",  # 轨迹叠加数据（JSON）
        "player-selection",  # 主球员筛选结果
        "player-selection-training-samples",  # 主球员筛选的训练样本
        "ball-overlay",  # 球的叠加数据
        "detections",  # 逐帧检测框（JSONL 文本）
        "ball-trajectory",  # 球轨迹
        "cleaned-ball-trajectory",  # 清洗后的球轨迹
        "bounce-events",  # 弹跳事件
        "reconstructed-ball-trajectory",  # 事件切分重建球轨迹
        "ball-semantic-timeline",  # 比赛语义驱动球搜索策略诊断
        "ball-semantic-boundary-eval",  # 语义回合边界校准评估
        "multiview-ball-stereo-evidence",  # 多视角球立体证据（不可变原始证据）
        "analysis-overlay-video",  # 分析叠加视频（mp4 文件）
        "position-heatmaps",  # 位置热力图清单
        "position-scatter-plots",  # 位置散点图清单
        "roster",  # global-player-roster.v1（诊断 / 映射 contract）
        "fused-player-overlay",  # multiview-fused-player-overlay.v1（joint 模式正式球员叠加层）
        "player-display-diagnostics",  # player-display-diagnostics.v1（逐球员逐 stage 显示漏斗）
        "four-player-identification-quality",
        "pose-overlay",  # 姿态骨架叠加
        "player-trajectories",  # 球员轨迹
        "player-render-trajectories",  # 渲染轨迹（逐帧坐标，仅用于小地图）
        "performance-insights",  # performance-insights.v1（表现洞察事实层）
        "shot-rally-events",  # shot-rally-events.v1（canonical Rally/Shot 事实层）
        "shot-landings",  # shot-landings.v1（canonical Shot 落点事实层）
        "metric-snapshot",  # metric-snapshot.v1（分母感知描述性指标）
        "kitchen-arrival",  # kitchen-arrival.v1（发球队厨房线到位事实）
        "normalized-metrics",  # normalized-metric-snapshot.v1（规范化指标中间层）
        "bootstrap-binding-audit",  # bootstrap-binding-audit.v1（身份连续性审计）
        "fused-trajectory",  # 多视角融合球员轨迹（Parent 命名空间产物）
        "fusion-diagnostics",  # 多视角融合诊断（融合质量）
        "fused-manifest",  # 多视角产物清单（Parent 唯一产品出口）
        "serve-events",  # 发球事件
        "serve-debug-candidates",  # 发球候选（调试用）
        "serve-score-series",  # 发球评分序列
        "serve-clips-manifest",  # 发球片段清单
        "serve-debug-overlay",  # 发球调试叠加视频
        "court-view-roi",  # 场地视角 ROI（感兴趣区域）
        "calibration-diagnostics",  # 标定质量诊断
    ],
    playback: bool = False,
    chunk: int | None = None,
    view_id: str | None = None,
    generation: str | None = None,
) -> JSONResponse | FileResponse | StreamingResponse:
    """
    读取浏览器可消费的分析 overlay 产物

    根据 artifact 名称，到磁盘找到对应的产物文件并返回。
    不同产物返回类型不同：视频返回文件、检测记录返回纯文本、其余返回 JSON。
    """
    # 先确认任务存在，不存在就直接报错
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")

    _STORAGE.resolve_capture_job_root(job_id, job.metadata.capture_take_id, True)

    # 下面一大段 if / elif 就是：根据 artifact 名称，
    # 用存储服务（_STORAGE）拼出对应的磁盘文件路径。
    # 每一种产物在 _STORAGE 里都有专门的路径方法。
    if artifact_name == "tracking-overlay":
        path = _STORAGE.tracking_overlay_json_path(job_id)
    elif artifact_name == "player-selection":
        path = _STORAGE.player_selection_json_path(job_id)
    elif artifact_name == "player-selection-training-samples":
        path = _STORAGE.player_selection_training_samples_json_path(job_id)
    elif artifact_name == "ball-overlay":
        path = _STORAGE.ball_overlay_json_path(job_id)
    elif artifact_name == "detections":
        path = _STORAGE.detections_jsonl_path(job_id)
    elif artifact_name == "ball-trajectory":
        path = _STORAGE.ball_trajectory_json_path(job_id)
    elif artifact_name == "cleaned-ball-trajectory":
        path = _STORAGE.cleaned_ball_trajectory_json_path(job_id)
    elif artifact_name == "bounce-events":
        path = _STORAGE.bounce_events_json_path(job_id)
    elif artifact_name == "reconstructed-ball-trajectory":
        path = _STORAGE.reconstructed_ball_trajectory_json_path(job_id)
    elif artifact_name == "ball-semantic-timeline":
        path = _STORAGE.ball_semantic_timeline_json_path(job_id)
    elif artifact_name == "ball-semantic-boundary-eval":
        path = _STORAGE.ball_semantic_boundary_eval_json_path(job_id)
    elif artifact_name == "multiview-ball-stereo-evidence":
        path = _STORAGE.multiview_ball_stereo_evidence_path(job_id)
    elif artifact_name == "analysis-overlay-video":
        path = _STORAGE.analysis_overlay_video_path(job_id)
    elif artifact_name == "position-heatmaps":
        path = _STORAGE.heatmaps_manifest_json_path(job_id)
    elif artifact_name == "position-scatter-plots":
        path = _STORAGE.scatter_plots_manifest_json_path(job_id)
    elif artifact_name == "roster":
        path = _STORAGE.roster_manifest_json_path(job_id)
    elif artifact_name == "fused-player-overlay":
        path = _STORAGE.fused_player_overlay_json_path(job_id)
    elif artifact_name == "player-display-diagnostics":
        path = _STORAGE.player_display_diagnostics_json_path(job_id)
    elif artifact_name == "four-player-identification-quality":
        path = _STORAGE.four_player_identification_quality_json_path(job_id)
    elif artifact_name == "pose-overlay":
        path = _STORAGE.pose_overlay_json_path(job_id)
    elif artifact_name == "player-trajectories":
        path = _STORAGE.player_trajectory_json_path(job_id)
    elif artifact_name == "player-render-trajectories":
        path = _STORAGE.player_render_trajectory_path(job_id)
    elif artifact_name == "performance-insights":
        path = _STORAGE.performance_insights_json_path(job_id)
    elif artifact_name == "shot-rally-events":
        path = _STORAGE.shot_rally_events_json_path(job_id)
    elif artifact_name == "shot-landings":
        path = _STORAGE.shot_landings_json_path(job_id)
    elif artifact_name == "metric-snapshot":
        path = _STORAGE.metric_snapshot_json_path(job_id)
    elif artifact_name == "kitchen-arrival":
        path = _STORAGE.kitchen_arrival_json_path(job_id)
    elif artifact_name == "normalized-metrics":
        path = _STORAGE.normalized_metrics_json_path(job_id)
    elif artifact_name == "bootstrap-binding-audit":
        path = _STORAGE.bootstrap_binding_audit_json_path(job_id)
    elif artifact_name == "fused-trajectory":
        path = _STORAGE.fused_trajectory_json_path(job_id)
    elif artifact_name == "fusion-diagnostics":
        path = _STORAGE.fusion_diagnostics_json_path(job_id)
    elif artifact_name == "fused-manifest":
        path = _STORAGE.fusion_manifest_json_path(job_id)
    elif artifact_name == "serve-events":
        path = _STORAGE.serve_events_json_path(job_id)
    elif artifact_name == "serve-debug-candidates":
        path = _STORAGE.serve_debug_candidates_json_path(job_id)
    elif artifact_name == "serve-score-series":
        path = _STORAGE.serve_score_series_json_path(job_id)
    elif artifact_name == "serve-clips-manifest":
        path = _STORAGE.serve_clips_manifest_json_path(job_id)
    elif artifact_name == "court-view-roi":
        path = _STORAGE.court_view_roi_json_path(job_id)
    elif artifact_name == "calibration-diagnostics":
        path = _STORAGE.calibration_diagnostics_json_path(job_id)
    else:
        # 上面没显式列出的（如 serve-debug-overlay）走这个兜底分支
        path = _STORAGE.serve_debug_overlay_video_path(job_id)

    if (playback or chunk is not None) and artifact_name in {"fused-player-overlay", "pose-overlay"}:
        if chunk is not None and chunk < 0:
            raise HTTPException(status_code=422, detail="Overlay playback chunk must be nonnegative")
        from app.services.overlay_playback import read_playback_manifest, playback_chunk_path
        manifest = read_playback_manifest(path)
        if manifest is not None:
            metadata = manifest["metadata"]
            if generation is not None and generation != manifest["source_signature"]:
                raise HTTPException(status_code=409, detail="Overlay playback generation changed; reload analysis")
            if chunk is None:
                return JSONResponse(public_artifact(metadata))
            if view_id not in manifest["chunks"]:
                raise HTTPException(status_code=404, detail="Overlay playback view not found")
            part = playback_chunk_path(path, manifest, view_id=view_id, chunk=chunk)
            return _public_json_file(part) if part is not None else JSONResponse({"frames": []})
        if chunk is not None:
            raise HTTPException(status_code=409, detail="Overlay playback index unavailable; reload analysis")

    # 文件不存在就报错
    if not path.exists():
        if artifact_name == "four-player-identification-quality":
            return JSONResponse(
                {
                    "schema_version": "four-player-identification-quality.v1",
                    "job_id": job_id,
                    "status": "unavailable",
                    "detail": "该历史任务未生成四人识别质量产物",
                    "algorithm_version": "unknown",
                    "players": {},
                    "verdict": "unavailable",
                }
            )
        raise HTTPException(status_code=404, detail="Analysis artifact not found")

    # 按产物类型决定返回方式：
    # 1) 视频类（叠加调试视频、分析叠加视频）→ 直接返回 mp4 文件
    if artifact_name in {"serve-debug-overlay", "analysis-overlay-video"}:
        return FileResponse(path, media_type="video/mp4")
    # 2) 检测记录是 JSONL（每行一个 JSON 对象）→ 以纯文本返回，方便逐行读取
    if artifact_name == "detections":
        # 按整行组块，转义或键名不会被块边界截断。正常文件也支持 Range。
        with path.open("rb") as handle:
            while lines := handle.readlines(1024 * 1024):
                if artifact_needs_projection(b"".join(lines)):
                    return StreamingResponse(_public_detections(path), media_type="application/x-ndjson")
        return FileResponse(path, media_type="application/x-ndjson")
    # 3) 其余都是 JSON 文件 → 读取后以 JSON 形式返回
    if artifact_name == "reconstructed-ball-trajectory":
        from app.services.ball_playback_artifact import playback_path

        compact_path = playback_path(path)
        if compact_path.is_file() and compact_path.stat().st_mtime_ns >= path.stat().st_mtime_ns:
            return _public_json_file(compact_path)
    else:
        overlay = artifact_name == "fused-player-overlay" and job.analysisKind == "multiview"
        return _public_json_file(path, overlay_job=job if overlay else None)
    # 无紧凑文件时，原始证据仍需裁剪 diagnostics。
    payload = _STORAGE.read_json(path)
    if isinstance(payload, dict):
        # The immutable artifact retains per-tick forensic diagnostics (hundreds
        # of MB for a full match). Playback needs the complete paths/events, not
        # candidate filtering histories duplicated in diagnostics.
        payload = {**payload, "diagnostics": {
            key: value for key, value in (payload.get("diagnostics") or {}).items()
            if key in {"counters", "failure_reason", "pipeline", "quality_gate_version", "overall_status"}
        }}
    return JSONResponse(public_artifact(_json_compatible(payload)))


@router.get("/jobs/{job_id}/artifacts/position-visualization-images/{kind}/{file_name}", response_model=None)
def read_position_visualization_image(
    job_id: str,
    kind: Literal["heatmaps", "scatter_plots"],
    file_name: str,
) -> FileResponse:
    """读取位置可视化 manifest 中引用的 PNG 图片。"""
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    safe_name = Path(file_name).name
    if safe_name != file_name or not safe_name.lower().endswith(".png"):
        raise HTTPException(status_code=404, detail="Analysis artifact not found")
    base_dir = _STORAGE.heatmaps_dir(job_id) if kind == "heatmaps" else _STORAGE.scatter_plots_dir(job_id)
    path = base_dir / safe_name
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Analysis artifact not found")
    return FileResponse(path, media_type="image/png")


@router.get("/jobs/{job_id}/visualization-data", response_model=None)
def read_structured_visualization_data(job_id: str) -> JSONResponse | FileResponse:
    """返回结构化可视化数据，供前端 SVG 渲染。

    旧 job / job 未完成时返回 404，前端据此降级到 PNG。
    """
    job = get_mock_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    path = _STORAGE.structured_visualization_data_path(job_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Structured visualization data not available")
    return _public_json_file(path)
