"""仅供 HTTP 使用。公开 DTO 不参与内部记录持久化。"""
from __future__ import annotations

import re
from typing import Literal

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, create_model

from app.analysis_runtime.contracts import ArtifactManifest, ModularRunManifest, NodeRun
from app.analysis_runtime.hashing import AnalysisRuntimeError
from app.schemas.analysis import AnalysisJobSummary, AnalysisUploadMetadata, AnalysisReport, AnalysisStage
from app.schemas.pipeline import AnalysisArtifacts, AnalysisPipelineResult, PipelineStageResult
from app.services import recording_source_service as lineage
from app.services.analysis_run_trace import redact_host_paths


class SourceAssetRef(BaseModel):
    kind: Literal["upload", "recording", "sync_recording", "prerecorded"]
    sourceId: str


def _fields(model, names):
    """只沿用明确列出的字段类型、约束和缺省值。"""
    return {key: (model.model_fields[key].annotation, model.model_fields[key]) for key in names.split()}


PublicMetadata = create_model(
    "PublicMetadata",
    **_fields(AnalysisUploadMetadata, """
        videoId fileName fileSize sourceFps matchTitle venue matchDate matchFormat cameraAngle athleteLabel
        level recording_session_id capture_take_id camera_slot
    """),
)

PublicNode = create_model(
    "PublicNode",
    **_fields(NodeRun, """
        node_key capability_id implementation_id implementation_version configuration_digest status
        node_attempt artifact error_code failure_class message counters
    """),
)

PublicArtifacts = create_model(
    "PublicArtifacts",
    # 磁盘路径不公开；结果页只需知道区域可视化是否存在以及从哪里读取。
    structured_visualization_data_url=(str | None, None),
    **_fields(AnalysisArtifacts, """
        artifact_storage_status artifact_storage_reason match_state_segmentation_url
        match_state_segmentation_status match_state_segmentation_detail tracking_overlay_url
        player_selection_url player_selection_training_samples_url detections_url ball_overlay_url
        ball_trajectory_url cleaned_ball_trajectory_url bounce_events_url reconstructed_ball_trajectory_url
        ball_semantic_timeline_url ball_semantic_boundary_eval_url multiview_ball_stereo_evidence_url
        analysis_overlay_video_url heatmaps_url scatter_plots_url pose_overlay_url serve_events_url
        serve_debug_candidates_url serve_score_series_url serve_clips_manifest_url serve_debug_overlay_url
        player_trajectory_url player_render_trajectory_url player_render_trajectory_status
        player_render_trajectory_detail performance_insights_url performance_insights_status
        performance_insights_detail shot_rally_events_url shot_rally_events_status shot_rally_events_detail
        shot_landings_url shot_landings_status shot_landings_detail metric_snapshot_url
        metric_snapshot_status metric_snapshot_detail kitchen_arrival_url kitchen_arrival_status
        kitchen_arrival_detail kitchen_arrival_card_enabled normalized_metrics_url normalized_metrics_status
        normalized_metrics_detail roster_url roster_status roster_detail fused_player_overlay_url
        fused_player_overlay_status fused_player_overlay_detail player_display_diagnostics_url
        player_display_diagnostics_status player_display_diagnostics_detail
        four_player_identification_quality_url four_player_identification_quality_status
        four_player_identification_quality_detail court_view_roi_url source_video_url
        calibration_diagnostics_url tracking_overlay_status tracking_overlay_detail player_selection_status
        player_selection_detail detections_status detections_detail ball_overlay_status ball_overlay_detail
        ball_trajectory_status ball_trajectory_detail cleaned_ball_trajectory_status
        cleaned_ball_trajectory_detail bounce_events_status bounce_events_detail
        reconstructed_ball_trajectory_status reconstructed_ball_trajectory_detail
        ball_semantic_timeline_status ball_semantic_timeline_detail ball_semantic_boundary_eval_status
        ball_semantic_boundary_eval_detail multiview_ball_stereo_evidence_status
        multiview_ball_stereo_evidence_detail analysis_overlay_video_status analysis_overlay_video_detail
        position_visualizations_status position_visualizations_detail pose_overlay_status
        pose_overlay_detail serve_events_status serve_events_detail serve_debug_artifacts_status
        serve_debug_artifacts_detail player_trajectory_status player_trajectory_detail court_view_roi_status
        court_view_roi_detail analysis_window analysis_overlay_video_metadata
    """),
)

PublicStage = create_model(
    "PublicStage",
    **_fields(AnalysisStage, """
        id label status detail startedAt endedAt durationMs progress errorCode publicMessage
        failureClass retryCount counters
    """),
)

class PublicJointView(BaseModel):
    """双机位结果页切换画面所需的展示字段；不含 cameraId 等来源绑定信息。"""

    cameraSlot: Literal["cam_1", "cam_2"]
    videoId: str | None = None
    calibrationId: str | None = None
    courtOrientation: Literal["identity", "rotate_180", "mirror_x", "mirror_y"] | None = None
    imageWidth: int | None = None
    imageHeight: int | None = None
    sourceTimestampOffsetMs: float | None = None
    sourceTimestampRate: float | None = None
    sourceTimestampMappingStatus: Literal["available", "degraded", "unavailable"] | None = None


PublicJob = create_model(
    "PublicJob",
    jointViewInputs=(list[PublicJointView], []),
    stages=(list[PublicStage], ...),
    metadata=(PublicMetadata, ...),
    nodeRuns=(list[PublicNode], ...),
    sourceStatus=(Literal["verified_recording", "upload", "unknown"], ...),
    sourceAssetRef=(SourceAssetRef | None, ...),
    **_fields(AnalysisJobSummary, """
        id analysisEngine planId planHash resultKind analysisTargets resultCompleteness status
        canonicalStatus displayStatus stage progress createdAt updatedAt queuedAt startedAt finishedAt
        cancelRequestedAt canceledAt workerId workerPid workerRunId claimedAt workerHeartbeatAt
        lastProgressAt interruptedAt interruptionCode priority attempt inputSignature configSignature
        analysisVersion previousJobId frameStride sourceFps reportId errorMessage errorCode
        publicErrorMessage internalErrorMessage failureEvidence retryHistory artifactStorageStatus
        artifactStorageReason runTrace videoId calibrationId analysisMode clipStartMs clipEndMs
        captureSegmentId segmentVersion recordingSessionId cameraSlot enableModelInference
        enablePoseInference analysisKind visibility jobRole parentJobId analysisScope orchestrationStatus
        segmentationRequired segmentationPrerequisiteJobId segmentationRunId windowPlanHash
        segmentationStatus segmentationErrorCode segmentationArtifactRef fusionRunId executionMode
        debugTraceEnabled jointRunId sourceJobs referenceViewId canonicalFrameId syncCalibrationRevision
        sceneCalibrationRevision sceneCalibrationMode sceneCalibrationStatus rosterSnapshotHash rosterStatus
        analysisRallyContextSetHash analysisRallyContextStatus rallyContextMode viewRuns
    """),
)


PublicReport = create_model(
    "PublicReport",
    metadata=(PublicMetadata, ...),
    **_fields(AnalysisReport, """
        version source jobId reportId generatedAt match session dashboardMetrics reportDefinitions
        reportActions playerMarkers shotTrajectories videoOverlayLabels timelineMarkers highlights
        coachNotes diagnoses trainingRecommendations drillRecommendations shotRows skillRatings
        progressPoints performanceInsights
    """),
)

PublicPipelineStage = create_model(
    "PublicPipelineStage",
    **_fields(PipelineStageResult, """
        id label status detail started_at finished_at duration_ms progress error_code public_message
        retry_count counters
    """),
)

PublicResult = create_model(
    "PublicResult",
    artifacts=(PublicArtifacts, ...),
    stages=(list[PublicPipelineStage], ...),
    **_fields(AnalysisPipelineResult, """
        job_id video_id calibration_id status generated_at tracks metrics message match_context
        observed_player_count analysis_window requested_execution_mode effective_multiview_mode
        execution_mode authoritative_joint_eligible
    """),
)

PublicArtifactManifest = create_model(
    "PublicArtifactManifest",
    **_fields(ArtifactManifest, """
        schema_version ref cache_key content_sha256 created_at created_by_job_id node_key
        implementation_id implementation_version inputs quality coordinates units
    """),
)


class PublicArtifactDetail(BaseModel):
    manifest: PublicArtifactManifest
    availability: str


PublicManifest = create_model(
    "PublicManifest",
    nodes=(list[PublicNode], ...),
    artifact_details=(list[PublicArtifactDetail], ...),
    **_fields(ModularRunManifest, """
        schema_version result_kind analysis_engine job_id plan_id plan_hash status completeness
        targets artifacts created_at
    """),
)


# 任务 DTO 的动态扩展字段也不能夹带内部记录。产物只排除明确的内部记录
# 容器和路径字段，不把算法自己的 provenance、viewBindings 等当成来源快照。
_ARTIFACT_PRIVATE = {
    "analysisjobrecord", "recordingsourcesnapshot", "trustedartifactlocation", "trustedsource",
    "sessiondir", "internalmessage", "mediapath", "timingpath", "storageroot", "rootpath", "sidecarpath",
}
_PRIVATE = _ARTIFACT_PRIVATE | {
    "invalidlineage", "declaredby", "provenance", "storageid", "relativekey",
    "rootdigest", "volumeid", "sourcefingerprint", "viewbindings", "jointviewinputs", "multiviewviews",
}
# 路径可以含空格，所以匹配到行尾；但斜杠后紧跟空白是正文里的分隔符
# （如阶段说明“双视频 / 双标定 / 同步信息检查通过”），不能当成路径吞掉后半句。
# /reports/<类型> 是报告入口的前端路由，不是宿主路径。
_PATH = re.compile(
    r"""(?i:file://)[^"'<>\r\n]*|(?<![\w/])/(?!api/|assets/|static/|reports/(?:movement|diagnosis|performance)(?![^"'<>\r\n])|/|\s)[^"'<>\r\n]+"""
    r"""|(?<!\w)[a-zA-Z]:[\\/][^"'<>\r\n]*|(?:\\\\|(?<![:/])//)[^"'<>\r\n]+"""
)
# 整条隐藏仅用于日志、运行轨迹和异常等可能含序列化内部记录的文本出口。
_INTERNAL_TEXT = re.compile(
    r"analysis_?job_?record|recording_?source_?snapshot|trusted_?artifact_?location|"
    r"source_?fingerprint|declared_?by|root_?digest|volume_?id|session_?dir|verified_internal|"
    r"storage_?id|relative_?key|view_?bindings|file://", re.I
)
_DIAGNOSTIC_KEYS = {"log", "logs", "traceback", "exception", "errormessage", "internalerrormessage"}

# 匹配所有斜杠和转义（包括 JSON 的 \/、Unicode 转义），NUL 覆盖 UTF-16/32。
# 与慢路径共用键集合，允许大小写和任意下划线；历史非有限数仍需转换为 null。
_LOWER = bytes(range(256)).lower()
_ARTIFACT_KEY = re.compile(
    rb'"(?:' + b"|".join(key.encode() for key in sorted(_ARTIFACT_PRIVATE | _DIAGNOSTIC_KEYS)) + rb')"\s*:'
)


def artifact_needs_projection(raw: bytes) -> bool:
    # 单字节成员检测走原生扫描，避免在每个引号处执行忽略大小写的复杂分支。
    if any(marker in raw for marker in (b"/", b"\\", b"\x00", b"NaN", b"Infinity")):
        return True
    return _ARTIFACT_KEY.search(raw.translate(_LOWER, b"_")) is not None


def _project(value, private, diagnostic):
    if isinstance(value, str):
        if diagnostic and _INTERNAL_TEXT.search(value):
            return "<redacted>"
        return _PATH.sub("<path>", redact_host_paths(value))
    if isinstance(value, (list, tuple)):
        return [_project(item, private, diagnostic) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            name = str(key).replace("_", "").lower()
            if name not in private:
                result[_project(key, private, diagnostic)] = _project(
                    item, private, diagnostic or name in _DIAGNOSTIC_KEYS
                )
        return result
    return value


def public_json(value, *, diagnostic=False):
    return _project(value, _PRIVATE, diagnostic)


def public_result(result):
    payload = public_json(result.model_dump(mode="json"))
    if result.artifacts.structured_visualization_data_path:
        payload["artifacts"]["structured_visualization_data_url"] = (
            f"/api/analysis/jobs/{result.job_id}/visualization-data"
        )
    return payload


def public_artifact(value):
    return _project(value, _ARTIFACT_PRIVATE, False)


class AnalysisRoute(APIRoute):
    """FastAPI 默认 422 会回显整个无效请求，包括客户端传入的路径和伪造字段。"""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def validated(request):
            try:
                return await handle(request)
            except RequestValidationError as exc:
                errors = [{k: error[k] for k in ("loc", "msg", "type")} for error in exc.errors()]
                raise HTTPException(422, detail=public_json(errors, diagnostic=True)) from exc

        return validated


def _current_ref(source, db):
    """冻结身份与当前素材分开。卷离线、同名会话或登记变化只取消素材认领。"""
    if not source or not source.videoId:
        return None
    try:
        with lineage.registry(db) as current:
            if source.kind == "upload":
                video = lineage.video_service.get_available_video(source.videoId)
                if video and video.id == source.videoId and video.source == "upload":
                    return {"kind": "upload", "sourceId": video.id}
                return None
            videos = [v for v, _, _ in source.viewBindings] or [source.videoId]
            if not all(lineage.video_service.get_available_video(video) for video in videos):
                return None
            reg = lineage.registration(current, source.sessionId, source.captureTakeId, videos, source.cameraSlot)
            if not reg.session or reg.session_type != source.sessionType or reg.take_id != source.captureTakeId:
                return None
            if source.viewBindings and set(source.viewBindings) != lineage.registered_bindings(reg):
                return None
            if reg.session_type == "prerecorded":
                return {"kind": "prerecorded", "sourceId": reg.take_id}
            return {"kind": reg.session_type, "sourceId": reg.session_id}
    except AnalysisRuntimeError:
        return None


def _legacy_upload(job):
    """引入来源快照前的普通上传：任务没有任何录制或相机声明，且登记明确该视频来自上传。

    只用于公开展示归属，不写回记录，也不让旧任务参与来源等价判断或复用。
    """
    meta = job.metadata
    declared = (job.recordingSessionId, meta.recording_session_id, meta.capture_take_id, job.cameraSlot,
                meta.camera_slot, meta.camera_id, meta.session_dir, job.captureSegmentId, job.parentJobId)
    if (getattr(job, "invalidLineage", False) or getattr(job, "recordingSourceSnapshot", None)
            or job.analysisKind != "single_view" or any(declared)):
        return None
    if not job.videoId or meta.videoId not in (None, job.videoId):
        return None
    video = lineage.video_service.get_video(job.videoId)
    if not video or video.id != job.videoId or video.source != "upload":
        return None
    return lineage.snapshot_for(None, video.id, declared_by="legacy")


def public_job(job, db=None):
    source = lineage.resolve_job_source(job, db, canonicalize=False) or _legacy_upload(job)
    status = "unknown" if not source else "upload" if source.kind == "upload" else "verified_recording"
    sid = source.sessionId if source else None
    slot = source.cameraSlot if source else None
    payload = job.model_dump(mode="json", include=set(PublicJob.model_fields) - {"jointViewInputs"})
    payload.update(sourceStatus=status, sourceAssetRef=_current_ref(source, db),
                   recordingSessionId=sid, cameraSlot=slot)
    payload["metadata"].update(recording_session_id=sid, camera_slot=slot,
                               capture_take_id=source.captureTakeId if source else None,
                               videoId=source.videoId if source else None)
    if job.analysisEngine == "modular_v1":
        payload.pop("internalErrorMessage", None)
    # public_json 会按键名整段删除内部机位绑定，展示字段在其后按白名单单独加入。
    views = [{key: item.get(key) for key in PublicJointView.model_fields} for item in job.jointViewInputs]
    return PublicJob.model_validate({**public_json(payload), "jointViewInputs": views}).model_dump(mode="json")
