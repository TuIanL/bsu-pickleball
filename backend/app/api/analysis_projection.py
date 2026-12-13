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
    kind: Literal["upload", "recording", "sync_recording"]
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

PublicJob = create_model(
    "PublicJob",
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


# 动态诊断、日志和算法结果中的扩展字典也不能夹带内部字段。
_PRIVATE = {
    "analysisjobrecord", "recordingsourcesnapshot", "trustedartifactlocation", "invalidlineage",
    "trustedsource", "declaredby", "provenance", "sessiondir", "storageid", "relativekey",
    "rootdigest", "volumeid", "sourcefingerprint", "internalmessage", "mediapath", "timingpath",
    "storageroot", "rootpath", "viewbindings", "sidecarpath", "jointviewinputs", "multiviewviews",
}
_PATH = re.compile(
    r"""(?<![\w/])/(?!api/|assets/|static/|/)[^\s"'<>]+|(?<!\w)[a-zA-Z]:/[^"'<>\r\n]*|\\\\[^"'<>\r\n]+"""
)
# 日志、异常可能直接包含序列化的内部记录，整条隐藏。
_INTERNAL_TEXT = re.compile(
    r"analysis_?job_?record|recording_?source_?snapshot|trusted_?artifact_?location|"
    r"source_?fingerprint|declared_?by|root_?digest|volume_?id|session_?dir|verified_internal|"
    r"storage_?id|relative_?key|view_?bindings|file://", re.I
)


def public_json(value):
    if isinstance(value, str):
        if _INTERNAL_TEXT.search(value):
            return "<redacted>"
        return _PATH.sub("<path>", redact_host_paths(value))
    if isinstance(value, (list, tuple)):
        return [public_json(item) for item in value]
    if isinstance(value, dict):
        return {public_json(key): public_json(item) for key, item in value.items()
                if str(key).replace("_", "").lower() not in _PRIVATE}
    return value


class AnalysisRoute(APIRoute):
    """FastAPI 默认 422 会回显整个无效请求，包括客户端传入的路径和伪造字段。"""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def validated(request):
            try:
                return await handle(request)
            except RequestValidationError as exc:
                errors = [{k: error[k] for k in ("loc", "msg", "type")} for error in exc.errors()]
                raise HTTPException(422, detail=public_json(errors)) from exc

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
            return {"kind": reg.session_type, "sourceId": reg.session_id}
    except AnalysisRuntimeError:
        return None


def public_job(job, db=None):
    source = lineage.resolve_job_source(job, db, canonicalize=False)
    status = "unknown" if not source else "upload" if source.kind == "upload" else "verified_recording"
    sid = source.sessionId if source else None
    slot = source.cameraSlot if source else None
    payload = job.model_dump(mode="json", include=set(PublicJob.model_fields))
    payload.update(sourceStatus=status, sourceAssetRef=_current_ref(source, db),
                   recordingSessionId=sid, cameraSlot=slot)
    payload["metadata"].update(recording_session_id=sid, camera_slot=slot,
                               capture_take_id=source.captureTakeId if source else None,
                               videoId=source.videoId if source else None)
    if job.analysisEngine == "modular_v1":
        payload.pop("internalErrorMessage", None)
    return PublicJob.model_validate(public_json(payload)).model_dump(mode="json")
