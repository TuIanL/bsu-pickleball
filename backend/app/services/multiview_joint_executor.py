"""MultiViewJointExecutor —— joint_tracking_v2 执行体(design D10)。

Parent 被 claim 后:
    先持久化 `jointRunId` → 再打开视频/模型
    → 同步解码两路视频 + 双 view tracking(MultiViewJointRun)
    → compose_joint_result(GlobalPlayer 标签)→ 落盘 result.json

长任务语义:每 tick cancellation、进度、capture finally release。
失败:非 reference 视角降级 → joint_degraded(由 run 内部处理);reference 失败 → 抛错(failed)。
"""

from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from collections.abc import Mapping
from uuid import uuid4

from app.core.config import get_settings
from app.schemas.analysis import AnalysisJobSummary, ViewRunSummary, build_match_context
from app.schemas.pipeline import PipelineStageResult
from app.services.analysis_executor_dispatch import _resolve_analysis_dir
from app.services.analysis_window import resolve_analysis_window
from app.services.frame_timing_provider import FrameTimingProvider
from app.services.calibration_service import CalibrationService
from app.services.multiview_result_composer import MultiViewResultComposer
from app.services.storage_service import StorageService
from app.services.multiview_observability import build_recovery_episode_projection
from app.services.joint_debug_renderer import JointDebugRenderInputs, render_joint_debug_artifacts
from app.services.video_service import VideoService
from app.vision.court_view import compute_expanded_detection_roi
from app.vision.multiview.analysis_clock import CanonicalAnalysisClock
from app.vision.multiview.association_global import GlobalPlayerAssociator
from app.vision.multiview.court_frame import CourtOrientation, local_to_canonical
from app.vision.multiview.court_frame import load_canonical_court_frame
from app.vision.multiview.global_state import GlobalPlayerRegistry
from app.vision.multiview.guidance import (
    CrossViewGuidancePolicy,
    GuidanceGenerator,
    invert_homography,
)
from app.vision.multiview.fusion_run import default_run_output_dir
from app.vision.multiview.joint_types import JointViewInput
from app.vision.multiview.joint_view_runtime import JointViewRuntime
from app.vision.multiview.multiview_joint_run import MultiViewJointRun
from app.vision.multiview.offline_refinement import (
    RecoveredViewObservation,
    RefinementConfigSnapshot,
    RefinementViewContext,
)
from app.vision.multiview.recovery_config import P1OnlineRecoveryConfig
from app.vision.multiview.sync import load_sync_calibration
from app.vision.multiview.sync import resolve_sync_authority
from app.vision.multiview.artifact import evidence_summary_from_artifact
from app.vision.multiview.debug_trace import (
    JOINT_DEBUG_MANIFEST_FILENAME,
    JOINT_DEBUG_TRACE_FILENAME,
    build_joint_debug_manifest,
    write_joint_debug_trace,
)
from app.vision.player_tracking_engine.person_detector import PersonDetector
from app.vision.player_tracking_engine.view_tracking_session import (
    build_view_tracking_config,
    build_view_tracking_session,
)

logger = logging.getLogger(__name__)


def _publish_joint_serve_candidates(*, job, result, runtime, storage, fps, frame_count) -> None:
    """Reuse the tracking-only serve detector; candidates are not confirmed serves."""
    from app.schemas.tracking import TrackingResult
    from app.vision.events.serve_start_detector import ServeStartDetector

    detector = ServeStartDetector()
    try:
        snapshot = runtime.tracking_session.snapshot()
        count = len(snapshot.overlay_frames)
        tracking = TrackingResult(
            video_id=job.videoId, fps=fps, frame_count=frame_count,
            processed_frame_count=count, frame_stride=job.frameStride,
            overlay_frames=snapshot.overlay_frames,
        )
        trajectory = runtime.tracking_session.build_player_trajectory_artifact(
            job_id=job.id, video_id=job.videoId, fps=fps, frame_count=frame_count,
            processed_frame_count=count, frame_stride=job.frameStride,
        )
        artifact = detector.detect(
            job_id=job.id, video_id=job.videoId, tracking=tracking,
            player_trajectories=trajectory, pose_frames=[],
        )
    except Exception as exc:  # Optional navigation must not invalidate tracking.
        logger.warning("joint serve candidate detection failed: %s", exc)
        artifact = detector.unavailable(
            job_id=job.id, video_id=job.videoId, detail=f"发球候选检测失败：{exc}",
        )
    path = storage.serve_events_json_path(job.id)
    storage.write_json_atomic(path, artifact.model_dump(mode="json"))
    result.artifacts.serve_events_json_path = str(path)
    result.artifacts.serve_events_url = f"/api/analysis/jobs/{job.id}/artifacts/serve-events"
    result.artifacts.serve_events_status = artifact.status
    result.artifacts.serve_events_detail = artifact.detail


def _recovered_to_dict(r: RecoveredViewObservation) -> dict[str, object]:
    """RecoveredViewObservation → recovered_view_observations.v1 元素。"""
    return {
        "view_id": r.view_id,
        "take_timestamp_ms": r.take_timestamp_ms,
        "source_frame_index": r.source_frame_index,
        "canonical_x_ft": r.canonical_x_ft,
        "canonical_y_ft": r.canonical_y_ft,
        "bbox": r.bbox,
        "confidence": r.confidence,
        "detection_origin": r.detection_origin,
        "global_player_id": r.global_player_id,
        "canonical_tick": r.canonical_tick,
        "source_timestamp_ms": r.source_timestamp_ms,
        "mapped_take_timestamp_ms": r.mapped_take_timestamp_ms,
        "selection_error_ms": r.selection_error_ms,
        "timing_authority": r.timing_authority,
        "sync_quality": r.sync_quality,
        "target_view_timing": {
            "source_timestamp_ms": r.source_timestamp_ms,
            "mapped_take_timestamp_ms": r.mapped_take_timestamp_ms,
            "selection_error_ms": r.selection_error_ms,
            "timing_authority": r.timing_authority,
            "sync_quality": r.sync_quality,
        },
        "donor_view": r.donor_view,
        "donor_source_frame_index": r.donor_source_frame_index,
        "donor_quality": r.donor_quality,
        "expected_global_position": list(r.expected_global_position) if r.expected_global_position else None,
        "residual_ft": r.residual_ft,
    }


def _with_samples(out, f1_trajectory: dict[str, object]):
    """构造一个 compose 消费的 F1 output(用 F1 trajectory + normalized samples)。

    保留 F0 snapshot / recovery evidence 等只读证据，供 fused overlay 消费
    （add-multiview-fused-player-overlay：overlay 需要 F0 snapshot 判定 strong/weak
    分支、donor 与 recency）。
    """
    from types import SimpleNamespace

    from app.vision.multiview.joint_artifact import load_fused_trajectory

    normalized = load_fused_trajectory(f1_trajectory)
    return SimpleNamespace(
        trajectory=f1_trajectory,
        normalized=normalized,
        diagnostics=out.diagnostics,
        debug_trace=getattr(out, "debug_trace", None),
        f0_snapshot=getattr(out, "f0_snapshot", None),
        recovery_evidence=getattr(out, "recovery_evidence", None) or [],
        anonymous_overlay_observations=getattr(out, "anonymous_overlay_observations", None) or [],
        overlay_context=getattr(out, "overlay_context", None),
    )


def _publish_refinement_artifacts(
    *,
    storage: StorageService,
    run_dir,
    out,
    outcome,
    run_id: str,
    capture_take_id: str,
    reference_view_id: str,
    authoritative_run: bool,
    snapshot_artifact: str | None,
):
    """Publish post-snapshot F1 artifacts in the fixed order and return compose input.

    F0 and its refinement snapshot are written by the caller before recovery
    starts. The parent manifest is intentionally not written here. The caller
    owns that last publication step so a mid-flight write failure can fall back
    to F0 without exposing a partial refinement manifest.
    """
    from app.vision.multiview.joint_artifact import (
        build_refinement_manifest,
        write_fused_v2,
        write_recovered_observations,
        write_refinement_diagnostics,
    )

    f0_artifact = "fused_player_trajectory.f0.v2.json"

    refinement = build_refinement_manifest(
        status=outcome.status,
        final_source=outcome.final_source,
        first_pass_artifact=f0_artifact,
        recovered_artifact="recovered_view_observations.v1.json" if outcome.recovered else None,
        refined_artifact="fused_player_trajectory.f1.v2.json"
        if outcome.final_source == "refined_f1" else None,
        f0_snapshot_artifact=snapshot_artifact,
        diagnostics_artifact="refinement_diagnostics.json",
        reason=outcome.reason,
    )
    compose_output = out
    if outcome.recovered:
        storage.write_json_atomic(
            run_dir / "recovered_view_observations.v1.json",
            write_recovered_observations([_recovered_to_dict(item) for item in outcome.recovered]),
        )
    if outcome.candidate_samples:
        f1_trajectory = write_fused_v2(
            run_id=run_id,
            capture_take_id=capture_take_id,
            reference_view_id=reference_view_id,
            samples=outcome.candidate_samples,
            authoritative_run=authoritative_run,
        )
        storage.write_json_atomic(run_dir / "fused_player_trajectory.f1.v2.json", f1_trajectory)
        if outcome.final_source == "refined_f1":
            compose_output = _with_samples(out, f1_trajectory)
    storage.write_json_atomic(
        run_dir / "refinement_diagnostics.json",
        write_refinement_diagnostics(
            status=outcome.status,
            final_source=outcome.final_source,
            diagnostics=outcome.diagnostics,
            reason=outcome.reason,
        ),
    )
    return refinement, compose_output


def _write_failed_refinement_fallback(
    *,
    storage: StorageService,
    run_dir,
    f0_snapshot_present: bool,
    reason: str,
):
    """Write diagnostics for an execution failure while keeping F0 final."""
    from app.vision.multiview.joint_artifact import build_refinement_manifest, write_refinement_diagnostics

    refinement = build_refinement_manifest(
        status="failed_fallback",
        final_source="first_pass_f0",
        first_pass_artifact="fused_player_trajectory.f0.v2.json",
        f0_snapshot_artifact=("f0_refinement_snapshot.v1.json" if f0_snapshot_present else None),
        diagnostics_artifact="refinement_diagnostics.json",
        reason=reason,
    )
    storage.write_json_atomic(
        run_dir / "refinement_diagnostics.json",
        write_refinement_diagnostics(
            status="failed_fallback",
            final_source="first_pass_f0",
            reason=reason,
        ),
    )
    return refinement


def _deserialize_joint_view_input(payload: Mapping[str, object]) -> JointViewInput:
    """Normalize persisted API camelCase input to the executor's snake_case type."""
    return JointViewInput(
        camera_slot=str(payload.get("camera_slot") or payload.get("cameraSlot") or ""),
        capture_track_id=str(payload.get("capture_track_id") or payload.get("captureTrackId") or ""),
        camera_id=str(payload.get("camera_id") or payload.get("cameraId") or ""),
        video_id=str(payload.get("video_id") or payload.get("videoId") or ""),
        calibration_id=str(payload.get("calibration_id") or payload.get("calibrationId") or ""),
        court_orientation=payload.get("court_orientation") or payload.get("courtOrientation"),
    )


def _build_ball_virtual_projection(
    calibration,
    view_input: JointViewInput,
    frame_size: tuple[int, int],
    scene_calibration=None,
):
    """从已有四角标定构造球侧近似虚拟相机；失败返回 None。"""
    if calibration is None or calibration.inverse_homography is None or len(calibration.keypoints) < 4:
        return None
    from app.vision.multiview.ball_stereo.virtual_camera import decompose_virtual_camera

    orientation = CourtOrientation(view_input.court_orientation or "identity")
    canonical_corners: list[list[float]] = []
    image_corners: list[list[float]] = []
    for keypoint in calibration.keypoints:
        x, y = local_to_canonical(float(keypoint.court.x), float(keypoint.court.y), orientation)
        canonical_corners.append([x, y])
        image_corners.append([float(keypoint.image.x), float(keypoint.image.y)])
    result = decompose_virtual_camera(
        view_id=view_input.camera_slot,
        inverse_homography=calibration.inverse_homography.values,
        image_width=int(frame_size[0]),
        image_height=int(frame_size[1]),
        orientation=orientation,
        corner_canonical=canonical_corners,
        corner_image=image_corners,
    )
    if not result.available or scene_calibration is None:
        return result if result.available else None
    scene_view = next(
        (item for item in scene_calibration.views if item.view_id == view_input.camera_slot),
        None,
    )
    if scene_view is None:
        return result
    from app.vision.multiview.ball_stereo.net_assisted_camera import refine_virtual_camera_for_scene

    return refine_virtual_camera_for_scene(
        result,
        court_world=canonical_corners,
        court_image=image_corners,
        scene_calibration=scene_calibration,
        view_id=view_input.camera_slot,
        court_orientation=orientation,
    )


def _build_canonical_ball_processor(
    *,
    parent: AnalysisJobSummary,
    settings,
    view_inputs: list[JointViewInput],
    runtimes: Mapping[str, JointViewRuntime],
    calibrations: Mapping[str, object],
    take_dir: Path | None = None,
    formal_window_plan: list[dict[str, object]] | None = None,
):
    """构造共享 canonical tick 的球 detector/tracker；模型或几何不可用时返回降级处理器。"""
    from app.vision.multiview.ball_stereo.canonical_runner import CanonicalBallStereoProcessor
    if not getattr(settings, "enable_ball_detection", True):
        return CanonicalBallStereoProcessor.unavailable(
            job_id=parent.id,
            take_id=parent.metadata.capture_take_id or "",
            reason="当前配置未启用球检测；本次仅运行球员跟踪",
        )
    if not getattr(settings, "enable_ball_reconstruction", True):
        # Basic 2D detections are published after tracking; do not create stereo/3D work.
        return None
    from app.vision.pickleball_game_analysis.ball_semantic_search_policy import (
        BallSearchPolicy,
        BallSemanticPolicyConfig,
        SemanticPolicyMode,
        SemanticTimelineProvider,
    )

    take_id = parent.metadata.capture_take_id or ""
    reference_view_id = parent.referenceViewId or view_inputs[0].camera_slot
    secondary_view_id = next(item.camera_slot for item in view_inputs if item.camera_slot != reference_view_id)
    if not settings.ball_model_path:
        return CanonicalBallStereoProcessor.unavailable(
            job_id=parent.id, take_id=take_id, reason="未配置球检测模型（PICKLEBALL_BALL_MODEL_PATH）"
        )

    scene_calibration = None
    if take_dir is not None and getattr(parent, "sceneCalibrationRevision", None):
        try:
            from app.services.metric_court_scene_service import MetricCourtSceneService

            scene_calibration = MetricCourtSceneService().get_revision(
                take_dir,
                int(parent.sceneCalibrationRevision),
            )
        except (FileNotFoundError, ValueError, OSError) as exc:
            logger.warning("metric scene revision unavailable for joint ball projection: %s", exc)

    projections: dict[str, object] = {}
    contact_projections: dict[str, object] = {}
    projection_sources: list[str] = []
    projection_metric_qualified: list[bool] = []
    height_uncertainties: list[float] = []
    projection_diagnostics: dict[str, dict[str, object]] = {}
    for item in view_inputs:
        virtual = _build_ball_virtual_projection(
            calibrations.get(item.camera_slot),
            item,
            runtimes[item.camera_slot].frame_size,
            scene_calibration=scene_calibration,
        )
        if virtual is not None:
            projections[item.camera_slot] = virtual.projection
            # 球网标记偏了会让微调后的相机方向出错，击球判定只用四角标定。
            corners_only = (
                virtual
                if scene_calibration is None
                else _build_ball_virtual_projection(
                    calibrations.get(item.camera_slot), item, runtimes[item.camera_slot].frame_size
                )
            )
            if corners_only is not None:
                contact_projections[item.camera_slot] = corners_only.projection
            source = str(getattr(virtual, "source", "homography_constrained_virtual"))
            diagnostics = dict(getattr(virtual, "disambiguation", {}) or {})
            projection_sources.append(source)
            projection_diagnostics[item.camera_slot] = {
                "source": source,
                "approximate": bool(getattr(virtual, "approximate", True)),
                **diagnostics,
            }
            projection_metric_qualified.append(
                source == "net_refined_virtual"
                and not bool(getattr(virtual, "approximate", True))
                and bool(diagnostics.get("metric_qualified", True))
            )
            uncertainty = diagnostics.get("height_uncertainty_ft")
            if isinstance(uncertainty, (int, float)) and math.isfinite(float(uncertainty)) and uncertainty >= 0:
                height_uncertainties.append(float(uncertainty))
    if reference_view_id not in projections or secondary_view_id not in projections:
        return CanonicalBallStereoProcessor.unavailable(
            job_id=parent.id,
            take_id=take_id,
            reason="双摄球路虚拟相机不可用（需要两路有效标定与图像尺寸）",
        )

    from app.vision.detectors.ball_adapter import YoloBallDetectorAdapter
    from app.vision.pickleball_game_analysis.ball_tracker import BallTracker, BallTrackerConfig

    # 同一模型 adapter 可被两个 tracker 复用；每个 view 仍保留独立 tracker 状态。
    detector = YoloBallDetectorAdapter(
        model_path=str(settings.ball_model_path),
        confidence_threshold=0.18,
        device=getattr(settings, "detector_device", None),
    )
    detectors = {item.camera_slot: detector for item in view_inputs}
    trackers = {
        item.camera_slot: BallTracker(
            detector=detector,
            config=BallTrackerConfig(
                effective_fps=max(float(parent.sourceFps or 30.0), 1.0) / max(1, int(parent.frameStride or 1)),
                frame_stride=max(1, int(parent.frameStride or 1)),
            ),
        )
        for item in view_inputs
    }
    configured_stage_timeout = float(getattr(settings, "job_stage_timeout_seconds", 0) or 0)
    # 球分析与 player joint 共用 canonical tick；给球侧预留独立预算，超时后只关闭
    # 球处理器，避免把球模型异常升级成 Parent 整体失败。
    ball_budget = configured_stage_timeout * 0.5 if configured_stage_timeout > 0 else None
    try:
        semantic_mode = SemanticPolicyMode(
            str(getattr(settings, "ball_semantic_policy_mode", "shadow") or "shadow").lower()
        )
    except ValueError:
        semantic_mode = SemanticPolicyMode.SHADOW
    semantic_config = BallSemanticPolicyConfig(
        mode=semantic_mode,
        enforce_authoritative_non_play=bool(
            getattr(settings, "ball_semantic_enforce_authoritative_non_play", False)
        ),
        enforced_rollout_enabled=bool(getattr(settings, "ball_semantic_enforced_rollout", False)),
        rollout_id=str(getattr(settings, "ball_semantic_rollout_id", "default") or "default"),
        semantic_timeline_enabled=bool(getattr(settings, "ball_semantic_timeline_enabled", True)),
        serve_prepare_confidence=float(getattr(settings, "ball_semantic_serve_prepare_confidence", 0.55)),
        serve_armed_confidence=float(getattr(settings, "ball_semantic_serve_armed_confidence", 0.70)),
        rally_end_min_evidence=int(getattr(settings, "ball_semantic_rally_end_min_evidence", 2)),
        policy_version=str(
            getattr(settings, "ball_semantic_policy_version", "semantic_boundary_policy.v1")
        ),
        min_confirm_ticks=int(getattr(settings, "ball_semantic_min_confirm_ticks", 2)),
        grace_window_sec=float(getattr(settings, "ball_semantic_grace_window_seconds", 0.20)),
        rescue_min_consecutive_ticks=int(
            getattr(settings, "ball_semantic_rescue_min_consecutive_ticks", 2)
        ),
        rescue_min_motion_pixels=float(
            getattr(settings, "ball_semantic_rescue_min_motion_pixels", 15.0)
        ),
        evidence_freshness_sec=float(
            getattr(settings, "ball_semantic_evidence_freshness_seconds", 0.50)
        ),
        conflict_penalty=float(getattr(settings, "ball_semantic_conflict_penalty", 0.25)),
        boundary_eval_enabled=bool(getattr(settings, "ball_semantic_boundary_eval_enabled", True)),
    )
    semantic_effective_windows = None
    if formal_window_plan is not None:
        from app.vision.pickleball_game_analysis.effective_time_windows import resolve_effective_windows

        semantic_effective_windows = resolve_effective_windows(
            analysis_window_plan=formal_window_plan,
            window_plan_bound=True,
        )
    if bool(getattr(settings, "enable_ball_semantic_policy", True)) and semantic_config.semantic_timeline_enabled:
        semantic_provider = (
            SemanticTimelineProvider.from_capture_take(take_id, config=semantic_config)
            if formal_window_plan is None
            else SemanticTimelineProvider.from_capture_take(
                take_id,
                effective_windows=semantic_effective_windows,
                config=semantic_config,
            )
        )
    else:
        semantic_provider = None
    metric_scene_ready = (
        scene_calibration is not None
        and getattr(scene_calibration, "status", None) == "ready"
        and len(projection_sources) == len(view_inputs)
        and len(projection_metric_qualified) == len(view_inputs)
        and all(projection_metric_qualified)
    )
    quality_reasons = sorted(
        {
            str(reason)
            for diagnostics in projection_diagnostics.values()
            for reason in diagnostics.get("quality_rejection_reasons", [])
        }
    )
    return CanonicalBallStereoProcessor(
        job_id=parent.id,
        take_id=take_id,
        reference_view_id=reference_view_id,
        secondary_view_id=secondary_view_id,
        detectors=detectors,
        trackers=trackers,
        projections=projections,
        contact_projections=contact_projections,
        runtimes=runtimes,
        frame_stride=parent.frameStride,
        source_fps=float(parent.sourceFps or 30.0),
        max_time_gate_ms=min(40.0, max(1.0, 1000.0 / max(float(parent.sourceFps or 30.0), 1.0))),
        max_duration_seconds=ball_budget,
        hybrid_enabled=bool(getattr(settings, "enable_hybrid_ball_trajectory", True)),
        semantic_provider=semantic_provider,
        semantic_policy=BallSearchPolicy(semantic_config) if semantic_provider is not None else None,
        scene_calibration_revision=(
            int(parent.sceneCalibrationRevision)
            if getattr(parent, "sceneCalibrationRevision", None) is not None
            else None
        ),
        camera_model_source=(
            "net_refined_virtual"
            if all(source == "net_refined_virtual" for source in projection_sources)
            else "homography_constrained_virtual"
            if all(source == "homography_constrained_virtual" for source in projection_sources)
            else "mixed_virtual"
        ),
        metric_validity=("metric_multiview" if metric_scene_ready else "approximate_multiview"),
        height_uncertainty_ft=max(height_uncertainties) if height_uncertainties else None,
        scene_quality={
            "scene_status": getattr(scene_calibration, "status", "missing") if scene_calibration is not None else "missing",
            "effective_status": "ready" if metric_scene_ready else "degraded",
            "camera_model_sources": projection_sources,
            "camera_diagnostics": projection_diagnostics,
            "metric_qualified": metric_scene_ready,
            "rejection_reasons": quality_reasons,
        },
        scene_metric_required=(
            str(getattr(parent, "sceneCalibrationMode", "approximate")) == "metric"
        ),
    )


@dataclass
class JointViewInput:
    """每路视角的输入契约（video + calibration + court orientation）。"""

    camera_slot: str = ""
    capture_track_id: str = ""
    camera_id: str = ""
    video_id: str = ""
    calibration_id: str = ""
    court_orientation: object | None = None



class MultiViewJointExecutor:
    """joint_tracking_v2 执行体:同步解码 + MultiViewJointRun + joint compose。"""

    def __init__(self, store, pipeline_factory) -> None:
        self.store = store
        self.pipeline_factory = pipeline_factory

    def execute(self, job: AnalysisJobSummary, token, progress_callback):
        parent = job
        storage = StorageService()
        settings = get_settings()
        capture_take_id = parent.metadata.capture_take_id
        captures: dict[str, object] = {}
        try:
            if not settings.enable_model_inference:
                raise RuntimeError("人物模型推理未启用，无法执行正式双摄分析。请启用 PICKLEBALL_ENABLE_MODEL_INFERENCE 后重试。")
            # 1) 幂等持久化 jointRunId(先于打开视频/模型),失败重试复用
            run_id = parent.jointRunId or f"mvr_{uuid4().hex[:12]}"
            if not parent.jointRunId:
                self.store.update(parent.id, jointRunId=run_id)
            self.store.update(parent.id, orchestrationStatus="joint_tracking")

            view_inputs = [
                _deserialize_joint_view_input(dict(item))
                for item in (parent.jointViewInputs or [])
            ]
            if len(view_inputs) < 2:
                raise RuntimeError(f"joint parent {parent.id} requires >=2 jointViewInputs")
            reference_view_id = parent.referenceViewId or view_inputs[0].camera_slot
            reference_input = next(item for item in view_inputs if item.camera_slot == reference_view_id)
            secondary_input = next(item for item in view_inputs if item.camera_slot != reference_view_id)
            reference_camera_id = reference_input.camera_id or reference_input.camera_slot
            secondary_camera_id = secondary_input.camera_id or secondary_input.camera_slot

            # 2) 解析视频 + 标定
            video_svc = VideoService()
            cal_svc = CalibrationService()
            videos: dict[str, object] = {}
            calibrations: dict[str, object] = {}
            for vi in view_inputs:
                video = video_svc.get_video(vi.video_id) if vi.video_id else None
                if video is None:
                    raise RuntimeError(f"joint view {vi.camera_slot} video unavailable")
                videos[vi.camera_slot] = video
                calibrations[vi.camera_slot] = (
                    cal_svc.get_calibration(vi.calibration_id) if vi.calibration_id else None
                )

            from app.services.joint_visual_checkpoint import load_joint_visual_checkpoint, report_reused_tracking
            storage.resolve_capture_job_root(parent.id, capture_take_id)
            # A tracking-only checkpoint cannot satisfy newly requested stereo
            # inference. Reuse is deliberately limited to the basic 2D profile.
            checkpoint = (load_joint_visual_checkpoint(job=parent, storage=storage, videos=videos)
                          if not getattr(settings, "enable_ball_reconstruction", True) else None)
            if checkpoint is not None:
                from app.services.joint_basic_visuals import publish_joint_basic_visuals
                report_reused_tracking(progress_callback, checkpoint)
                publish_joint_basic_visuals(
                    job=parent, result=checkpoint, storage=storage, settings=settings, videos=videos,
                    reference_view_id=reference_view_id, cancellation_token=token,
                    progress_callback=progress_callback,
                )
                result = storage.publicize_pipeline_result(checkpoint)
                storage.write_json_atomic(storage.output_json_path(parent.id), result.model_dump(mode="json"))
                self.store.update(parent.id, orchestrationStatus="completed")
                return result

            import cv2  # noqa: PLC0415

            ref_video = videos[reference_view_id]
            probe = cv2.VideoCapture(ref_video.path)
            fps = float(probe.get(cv2.CAP_PROP_FPS) or 30.0)
            width = int(probe.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(probe.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            frame_count = int(probe.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            probe.release()
            reference_timing_provider = FrameTimingProvider.from_media(
                ref_video.path,
                frame_count=frame_count,
                fps=fps,
                allow_nominal_fallback=False,
            )
            formal_plan = None
            formal_plan_bound = bool(parent.windowPlanHash and parent.segmentationRunId)
            if formal_plan_bound:
                plan_path = storage.formal_segmentation_artifact_path(
                    parent.id,
                    capture_take_id,
                    create_root=False,
                )
                try:
                    plan_payload = storage.read_json(plan_path) if plan_path.is_file() else None
                    plan = plan_payload.get("window_plan") if isinstance(plan_payload, dict) else None
                    if (
                        isinstance(plan_payload, dict)
                        and plan_payload.get("run_id") == parent.segmentationRunId
                        and isinstance(plan, dict)
                        and plan.get("run_id") == parent.segmentationRunId
                        and plan.get("plan_hash") == parent.windowPlanHash
                        and isinstance(plan.get("windows"), list)
                    ):
                        formal_plan = [item for item in plan["windows"] if isinstance(item, dict)]
                except Exception:
                    formal_plan = None
            if formal_plan_bound and formal_plan is None:
                raise RuntimeError("formal segmentation window plan unavailable or hash mismatch")
            window = resolve_analysis_window(
                source_duration_ms=int(reference_timing_provider.duration_seconds * 1000),
                source_frame_count=frame_count,
                fps=fps,
                # Decode continuously within the requested clip, including
                # the normal tracking pre/post roll around its boundaries.
                clip_start_ms=parent.clipStartMs,
                clip_end_ms=parent.clipEndMs,
                pre_roll_ms=getattr(settings, "pre_roll_ms", 1500),
                post_roll_ms=getattr(settings, "post_roll_ms", 500),
                timing_provider=reference_timing_provider,
            )
            window_metadata = window.metadata()
            if formal_plan is not None:
                window_metadata["window_plan"] = formal_plan
                window_metadata["window_plan_hash"] = parent.windowPlanHash

            match_ctx = build_match_context(
                parent.metadata.matchFormat if hasattr(parent.metadata, "matchFormat") else None
            )
            from app.database import get_session_factory
            from app.services.analysis_roster_runtime import load_runtime_roster

            roster_db = get_session_factory()()
            try:
                runtime_roster = load_runtime_roster(
                    roster_db,
                    parent.id,
                    getattr(parent, "rosterSnapshotHash", None),
                    expected_player_count=match_ctx.expected_player_count,
                )
            finally:
                roster_db.close()
            config = build_view_tracking_config(
                settings, match_ctx, fps=fps, frame_stride=parent.frameStride,
                frame_width=width, frame_height=height,
            )

            # 3) 每 view:session + runtime(cam_1 full / cam_2 perception)
            from app.services.dual_camera_sync import FrameTiming  # noqa: PLC0415

            runtimes: dict[str, JointViewRuntime] = {}
            cam2_frames: list[FrameTiming] = []
            timing_providers: dict[str, FrameTimingProvider] = {reference_view_id: reference_timing_provider}
            view_fps: dict[str, float] = {reference_view_id: fps}
            secondary_view_id = secondary_input.camera_slot
            orientations: dict[str, CourtOrientation] = {}
            detectors_by_view: dict[str, object] = {}
            homographies_by_view: dict[str, list[list[float]]] = {}
            view_geometry: dict[str, dict[str, object]] = {}
            recovery_config = P1OnlineRecoveryConfig()
            reference_homography = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
            for vi in view_inputs:
                cap = cv2.VideoCapture(videos[vi.camera_slot].path)
                captures[vi.camera_slot] = cap
                view_fps_value = float(cap.get(cv2.CAP_PROP_FPS) or fps)
                view_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or width)
                view_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or height)
                calibration = calibrations[vi.camera_slot]
                homography = (
                    calibration.homography.values
                    if calibration is not None and getattr(calibration, "homography", None) is not None
                    else None
                )
                roi = compute_expanded_detection_roi(None, view_width, view_height)
                detector = PersonDetector(
                        model_path=settings.default_detector_model,
                        conf_threshold=settings.detector_confidence,
                        device=settings.detector_device,
                        image_size=settings.joint_detector_image_size,
                )
                session_config = replace(
                    config,
                    fps=view_fps_value,
                    frame_width=view_width,
                    frame_height=view_height,
                    eligibility_policy="lock_only",
                )
                session = build_view_tracking_session(
                    detector=detector,
                    homography=homography or reference_homography,
                    roi_artifact=roi,
                    config=session_config,
                )
                scope = "full" if vi.camera_slot == reference_view_id else "perception"
                runtimes[vi.camera_slot] = JointViewRuntime(
                    view_input=vi, capture=cap, fps=view_fps_value, frame_size=(view_width, view_height),
                    homography=homography or reference_homography, roi_artifact=roi, tracking_session=session, scope=scope,
                )
                orientations[vi.camera_slot] = (
                    CourtOrientation(vi.court_orientation) if vi.court_orientation else CourtOrientation.identity
                )
                view_geometry[vi.camera_slot] = {
                    "orientation": orientations[vi.camera_slot],
                    "inverse_homography": invert_homography(homography) if homography is not None else None,
                    "frame_width": view_width,
                    "frame_height": view_height,
                    "available": homography is not None and bool(vi.court_orientation),
                }
                detectors_by_view[vi.camera_slot] = detector
                homographies_by_view[vi.camera_slot] = homography or reference_homography
                if vi.camera_slot == reference_view_id:
                    reference_homography = homography or reference_homography
                else:
                    sec_fps = view_fps_value
                    sec_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    timing_provider = FrameTimingProvider.from_media(
                        videos[vi.camera_slot].path,
                        frame_count=sec_count,
                        fps=sec_fps,
                        allow_nominal_fallback=False,
                    )
                    view_fps[vi.camera_slot] = sec_fps
                    runtimes[vi.camera_slot].fps = sec_fps
                    timing_providers[vi.camera_slot] = timing_provider
                    # SyncCalibration maps the reference take clock to the secondary
                    # camera's own normalized clock; do not subtract the reference
                    # camera's PTS from the secondary stream here.
                    cam2_frames = list(timing_provider.frames_with_origin())
                    secondary_view_id = vi.camera_slot

            # 4) clock + registry + associator + guidance
            analysis_dir = _resolve_analysis_dir(storage, parent, capture_take_id)
            take_dir = analysis_dir.parent if analysis_dir is not None else None
            sync = load_sync_calibration(take_dir) if take_dir is not None else None
            resolution = resolve_sync_authority(
                sync,
                reference_camera_id=reference_camera_id,
                secondary_camera_id=secondary_camera_id,
                timing_authority_by_view={
                    reference_camera_id: reference_timing_provider.provenance.authority,
                    secondary_camera_id: timing_providers[secondary_view_id].provenance.authority,
                },
                require_authoritative_calibration=bool(getattr(parent, "debugTraceEnabled", False)),
            )
            if getattr(parent, "debugTraceEnabled", False) and not resolution.authoritative_joint_eligible:
                raise RuntimeError(
                    "authoritative visual acceptance blocked: "
                    + (resolution.reason or "sync authority unavailable")
                )
            authority_reason = (
                resolution.reason if resolution.execution_mode != "joint_authoritative" else None
            )
            clock_sync = sync if resolution.structural_valid else None
            clock = CanonicalAnalysisClock(
                reference_view_id=reference_view_id, secondary_view_id=secondary_view_id,
                secondary_frames=cam2_frames, sync=clock_sync, secondary_camera_id=secondary_camera_id,
                reference_timing_provider=reference_timing_provider,
                secondary_timing_provider=timing_providers[secondary_view_id],
                reference_timing_authority=reference_timing_provider.provenance.authority,
                secondary_timing_authority=timing_providers[secondary_view_id].provenance.authority,
            )
            registry = GlobalPlayerRegistry(
                expected_player_count=match_ctx.expected_player_count,
                reference_view_id=reference_view_id,
                frozen_player_end_by_id=(runtime_roster.player_end_by_id if runtime_roster.available else None),
            )
            associator = GlobalPlayerAssociator(
                registry,
                max_association_distance_ft=3.0,
                switch_margin=recovery_config.association_switch_margin,
                reassociation_frames=recovery_config.association_reassociation_frames,
                reassociation_ambiguity_margin_ft=(
                    recovery_config.association_reassociation_ambiguity_margin_ft
                ),
                appearance_mode=getattr(settings, "four_player_appearance_mode", "shadow"),
            )
            gen = GuidanceGenerator(CrossViewGuidancePolicy())
            ball_processor = _build_canonical_ball_processor(
                parent=parent,
                settings=settings,
                view_inputs=view_inputs,
                runtimes=runtimes,
                calibrations=calibrations,
                take_dir=take_dir,
                formal_window_plan=formal_plan,
            )
            run = MultiViewJointRun(
                run_id=run_id, capture_take_id=capture_take_id, reference_view_id=reference_view_id,
                clock=clock, runtimes=runtimes, registry=registry, associator=associator,
                guidance_generator=gen, orientations=orientations,
                inverse_homography=invert_homography(reference_homography),
                frame_width=width, frame_height=height,
                view_geometry=view_geometry,
                recovery_config=recovery_config,
                canonical_frame_ref=load_canonical_court_frame(take_dir) if take_dir is not None else None,
                reference_timing_provider=reference_timing_provider,
                timing_authority_by_view={
                    reference_view_id: reference_timing_provider.provenance.authority,
                    secondary_view_id: timing_providers[secondary_view_id].provenance.authority,
                },
                sync_quality=resolution.sync_quality,
                execution_mode=resolution.execution_mode,
                authoritative_joint_eligible=resolution.authoritative_joint_eligible,
                debug_trace_enabled=bool(getattr(parent, "debugTraceEnabled", False)),
                runtime_roster=runtime_roster,
                ball_processor=ball_processor,
            )

            # Report prerequisite completion before the first joint progress event.
            if progress_callback is not None:
                now = datetime.now(UTC)
                if formal_plan is not None:
                    progress_callback(PipelineStageResult(
                        id="segment", label="回合自动切分", status="done", progress=100,
                        detail="已加载冻结的正式回合窗口计划", started_at=now, finished_at=now,
                    ))
                progress_callback(PipelineStageResult(
                    id="multiview-input-check", label="素材与同步检查", status="done", progress=100,
                    detail="双视频、标定、同步与人物推理配置检查通过", started_at=now, finished_at=now,
                ))

            # 5) 长任务执行(每 tick cancellation + 进度)
            last_progress_at = float("-inf")

            def on_progress(done: int, total: int) -> None:
                nonlocal last_progress_at
                if progress_callback is None:
                    return
                tick_time = time.monotonic()
                if done < total and tick_time - last_progress_at < 0.5:
                    return
                last_progress_at = tick_time
                now = datetime.now(UTC).isoformat()
                progress = min(95, max(5, int(done / max(1, total) * 95)))
                # joint 模式没有 dedicated child；把同一 canonical tick 进度投影到
                # Parent 内部的 A/B ViewRun，避免 API 长时间返回空对象或 queued 10%。
                self.store.update(
                    parent.id,
                    orchestrationStatus="joint_tracking",
                    viewRuns={
                        view_id: ViewRunSummary(
                            status="running",
                            stage="multiview-joint",
                            progress=progress,
                        )
                        for view_id in runtimes
                    },
                )
                progress_callback(
                    PipelineStageResult(
                        id="multiview-joint", label="双摄协同跟踪", status="active",
                        detail=f"已处理 {done}/{total} 个 canonical tick",
                        started_at=now, finished_at=now,
                        progress=progress,
                        public_message=f"双摄协同跟踪 {done}/{total}",
                    )
                )

            def on_ball_stage() -> None:
                self.store.update(parent.id, orchestrationStatus="joint_ball_analysis")
                if progress_callback is None:
                    return
                now = datetime.now(UTC)
                progress_callback(PipelineStageResult(
                    id="multiview-joint", label="双摄协同跟踪", status="done", progress=100,
                    detail="双摄协同跟踪完成", started_at=now, finished_at=now,
                ))
                progress_callback(PipelineStageResult(
                    id="multiview-ball-analysis", label="双摄球路分析", status="active", progress=1,
                    detail="正在解析击球事件并重建分段球路", started_at=now,
                ))

            def on_ball_progress(progress: int, detail: str) -> None:
                if progress_callback is None:
                    return
                now = datetime.now(UTC)
                progress_callback(PipelineStageResult(
                    id="multiview-ball-analysis", label="双摄球路分析", status="active",
                    progress=max(1, min(99, progress)), detail=detail, started_at=now,
                    public_message=detail,
                ))

            out = run.run(
                reference_fps=fps, frame_stride=parent.frameStride,
                reference_frame_start=window.decoded_start_frame,
                reference_frame_end=window.decoded_end_frame,
                metric_frame_start=window.requested_start_frame if window.enabled else 0,
                metric_frame_end=window.requested_end_frame if window.enabled else frame_count,
                analysis_window=window_metadata,
                cancellation_token=token, progress_callback=on_progress,
                ball_stage_callback=on_ball_stage, ball_progress_callback=on_ball_progress,
            )
            # joint tick 已结束；从这一刻起单独公开球路阶段，保证状态机不会把
            # future stage 点亮在 multiview-joint 仍 active 时。
            now = datetime.now(UTC)
            self.store.update(parent.id, orchestrationStatus="joint_ball_analysis")
            ball_output = getattr(out, "ball_analysis", None)
            ball_status = str(getattr(ball_output, "status", "unavailable"))
            ball_detail = str(getattr(ball_output, "detail", "双摄球路分析不可用"))
            pipeline_ball_status = {
                "succeeded": "done",
                "degraded": "partial",
                "unavailable": "unavailable",
                "failed": "failed",
            }.get(ball_status, "unavailable")
            if progress_callback is not None:
                progress_callback(
                    PipelineStageResult(
                        id="multiview-ball-analysis",
                        label="双摄球路分析",
                        status="active",
                        detail="正在整理 canonical 球路与立体证据",
                        started_at=now,
                        finished_at=now,
                        progress=10,
                        public_message="正在整理双摄球路",
                    )
                )
                progress_callback(
                    PipelineStageResult(
                        id="multiview-ball-analysis",
                        label="双摄球路分析",
                        status=pipeline_ball_status,
                        detail=ball_detail,
                        started_at=now,
                        finished_at=now,
                        progress=100,
                        public_message=ball_detail,
                    )
                )
            out.diagnostics.update(evidence_summary_from_artifact(out.trajectory))
            if ball_output is not None:
                out.diagnostics["ball_analysis"] = getattr(ball_output, "diagnostics", {})
            out.diagnostics["timing_provenance"] = {
                slot: provider.metadata() for slot, provider in timing_providers.items()
            }
            out.diagnostics["authority_reason"] = authority_reason
            out.diagnostics["authority_reason_codes"] = list(resolution.reason_codes)
            out.diagnostics["structural_valid"] = resolution.structural_valid
            out.diagnostics["timing_authority_by_view"] = {
                slot: provider.provenance.authority for slot, provider in timing_providers.items()
            }
            out.diagnostics["sync_quality"] = resolution.sync_quality
            out.diagnostics["execution_mode"] = resolution.execution_mode
            out.diagnostics["authoritative_joint_eligible"] = resolution.authoritative_joint_eligible
            out.diagnostics["requested_mode"] = parent.executionMode
            # 参考视角源帧尺寸（composer 生成 tracking_overlay / heatmaps 需要）
            out.diagnostics["frame_size"] = {"width": width, "height": height}

            run_dir = default_run_output_dir(analysis_dir, run_id) if analysis_dir is not None else None
            if getattr(parent, "debugTraceEnabled", False):
                if out.debug_trace is None:
                    raise RuntimeError("debug trace was enabled but joint run produced no trace")
                if run_dir is None:
                    raise RuntimeError("debug trace requires a persistent JointRun diagnostic directory")
                run_dir.mkdir(parents=True, exist_ok=True)
                trace_path = write_joint_debug_trace(run_dir / JOINT_DEBUG_TRACE_FILENAME, out.debug_trace)
                manifest = build_joint_debug_manifest(
                    run_id=run_id,
                    capture_take_id=capture_take_id,
                    config={
                        "debug_trace_enabled": True,
                        "requested_mode": parent.executionMode,
                        "execution_mode": resolution.execution_mode,
                        "frame_stride": parent.frameStride,
                        "p1_online_recovery_config": recovery_config.snapshot(),
                    },
                )
                manifest_path = storage.write_json_atomic(run_dir / JOINT_DEBUG_MANIFEST_FILENAME, manifest)
                out.diagnostics["joint_debug_trace"] = {
                    "schema_version": out.debug_trace["schema_version"],
                    "path": str(trace_path),
                    "manifest_path": str(manifest_path),
                }
            recovery_evidence = getattr(out, "recovery_evidence", None) or []
            if recovery_evidence:
                storage.write_json_atomic(
                    storage.recovery_episodes_json_path(parent.id, run_id),
                    build_recovery_episode_projection(
                        {
                            "run_id": run_id,
                            "capture_take_id": capture_take_id,
                            "ticks": recovery_evidence,
                        }
                    ),
                )

            # ---- F1 离线精修(只读 immutable F0;最后才更新 manifest)----
            from app.vision.multiview.offline_refinement import run_offline_refinement
            from app.vision.multiview.joint_artifact import (
                build_refinement_manifest,
                write_f0_refinement_snapshot,
            )

            f0_artifact = "fused_player_trajectory.f0.v2.json"
            compose_output = out  # 默认用 F0
            refinement_outcome = None  # F1 结果（run_dir 缺失 / 异常时保持 None）
            refinement = build_refinement_manifest(
                status="skipped_no_windows",
                final_source="first_pass_f0",
                first_pass_artifact=f0_artifact,
                reason=None,
            )
            if run_dir is not None:
                try:
                    run_dir.mkdir(parents=True, exist_ok=True)
                    # F0 is published before F1 starts. It is never overwritten.
                    storage.write_json_atomic(run_dir / f0_artifact, out.trajectory)
                    snapshot_artifact = "f0_refinement_snapshot.v1.json"
                    if out.f0_snapshot is not None:
                        storage.write_json_atomic(
                            run_dir / snapshot_artifact,
                            write_f0_refinement_snapshot(out.f0_snapshot),
                        )
                    else:
                        snapshot_artifact = None

                    if out.f0_snapshot is not None:
                        from app.services.joint_visual_checkpoint import save_joint_f0_checkpoint
                        save_joint_f0_checkpoint(
                            job=parent.model_copy(update={"jointRunId":run_id}),
                            diagnostics=out.diagnostics,storage=storage,videos=videos,run_dir=run_dir,
                        )

                    contexts = {}
                    for view_id in runtimes:
                        geometry = view_geometry.get(view_id, {})
                        # F1 never borrows reference geometry for a target view.
                        # An incomplete calibration is a deterministic skip.
                        if not geometry.get("available") or geometry.get("inverse_homography") is None:
                            continue
                        contexts[view_id] = RefinementViewContext(
                            view_id=view_id,
                            frame_provider=runtimes[view_id].get_frame,
                            detector=detectors_by_view[view_id],
                            homography=homographies_by_view[view_id],
                            inverse_homography=geometry["inverse_homography"],
                            orientation=orientations[view_id],
                            frame_width=int(geometry.get("frame_width") or runtimes[view_id].frame_size[0]),
                            frame_height=int(geometry.get("frame_height") or runtimes[view_id].frame_size[1]),
                            timing_metadata=timing_providers.get(view_id, reference_timing_provider).metadata(),
                        )
                    refinement_outcome = run_offline_refinement(
                        snapshot=out.f0_snapshot,
                        f0_trace=out.f0_trace,
                        f0_source_frames=out.f0_source_frames,
                        f0_global_positions=out.f0_global_positions,
                        view_contexts=contexts,
                        f0_samples=out.normalized.samples,
                        config=RefinementConfigSnapshot.from_online(recovery_config),
                        reference_view_id=reference_view_id,
                        secondary_view_id=secondary_view_id,
                        sync_quality=resolution.sync_quality,
                    )
                    refinement, compose_output = _publish_refinement_artifacts(
                        storage=storage,
                        run_dir=run_dir,
                        out=out,
                        outcome=refinement_outcome,
                        run_id=run_id,
                        capture_take_id=capture_take_id,
                        reference_view_id=reference_view_id,
                        authoritative_run=resolution.authoritative_joint_eligible,
                        snapshot_artifact=snapshot_artifact,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("offline refinement failed: %s", exc)
                    refinement = _write_failed_refinement_fallback(
                        storage=storage,
                        run_dir=run_dir,
                        f0_snapshot_present=out.f0_snapshot is not None,
                        reason=str(exc),
                    )

            # 6) compose + 落盘
            self.store.update(parent.id, orchestrationStatus="composing")
            # fused overlay 只读上下文（add-multiview-fused-player-overlay）：
            # view geometry + F1 recovered evidence + final_source，随 compose_output 传递
            try:
                from app.vision.multiview.fused_overlay_bundle import ViewGeometry

                overlay_geometry: dict[str, ViewGeometry] = {}
                for view_id, geometry in view_geometry.items():
                    if not geometry.get("available") or geometry.get("inverse_homography") is None:
                        continue
                    overlay_geometry[view_id] = ViewGeometry(
                        view_id=view_id,
                        orientation=geometry.get("orientation"),
                        inverse_homography=geometry["inverse_homography"],
                        frame_width=int(geometry.get("frame_width") or width),
                        frame_height=int(geometry.get("frame_height") or height),
                    )
                recovered_list = (
                    list(getattr(refinement_outcome, "recovered", None) or [])
                    if refinement_outcome is not None
                    else []
                )
                overlay_context = {
                    "view_geometry": overlay_geometry,
                    "recovered_observations": recovered_list,
                    "final_source": str(getattr(refinement, "final_source", "first_pass_f0")),
                    "anonymous_observations": list(
                        getattr(compose_output, "anonymous_overlay_observations", None) or []
                    ),
                }
                setattr(compose_output, "overlay_context", overlay_context)
            except Exception as exc:  # noqa: BLE001 - overlay 上下文缺失不中断 compose
                logger.warning("build overlay context failed (fused overlay may be unavailable): %s", exc)

            # ---- Bootstrap 启动窗口展示回填（fix-joint-bootstrap-visual-gap）----
            # display-only 旁路产物：把 reference view 已真实检测、但 bootstrap 窗口内未被
            # display 显示的观测按最终锁定身份 retrospective 填充。受开关控制（默认开），
            # 关闭即一键回滚，无数据迁移。失败不中断主流程。
            try:
                if os.environ.get("ENABLE_BOOTSTRAP_DISPLAY_BACKFILL", "1").lower() in {"1", "true", "yes"}:
                    from app.vision.multiview.bootstrap_display_backfill import (
                        BootstrapDisplayBackfillBuilder,
                    )

                    ref_runtime = runtimes.get(reference_view_id)
                    if ref_runtime is not None and ref_runtime.tracking_session is not None:
                        ref_snapshot = ref_runtime.tracking_session.snapshot()
                        ref_orientation = orientations.get(reference_view_id)
                        backfill_result = BootstrapDisplayBackfillBuilder().build(
                            initial_lock_assignments=ref_snapshot.initial_lock_assignments,
                            reference_positions=ref_snapshot.positions,
                            reference_orientation=ref_orientation,
                            reference_view_id=reference_view_id,
                            frame_stride=int(parent.frameStride or 1),
                            fps=float(fps),
                        )
                        setattr(
                            compose_output,
                            "bootstrap_display_backfill",
                            backfill_result.observations,
                        )
                        try:
                            bb_path = storage.bootstrap_display_backfill_json_path(parent.id)
                            bb_path.parent.mkdir(parents=True, exist_ok=True)
                            storage.write_json_atomic(bb_path, backfill_result.to_payload())
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("bootstrap_display_backfill 落盘失败（不影响主流程）：%s", exc)
            except Exception as exc:  # noqa: BLE001 - 回填失败不中断 compose
                logger.warning("bootstrap display backfill 构建失败（不影响主流程）：%s", exc)
            composer = MultiViewResultComposer(storage)
            if progress_callback:
                progress_callback(PipelineStageResult(
                    id="multiview-metrics", label="运动指标重算", status="active", progress=1,
                    detail="整理最终人物轨迹及正式人体叠加产物",
                ))
            result = composer.compose_joint_result(
                job=parent, joint_output=compose_output, reference_view_id=reference_view_id,
                message=(
                    "双摄协同分析完成(joint_tracking_v2)。"
                    if out.diagnostics.get("effective_mode") == "multiview_fused"
                    else "双摄分析完成，但副摄证据不可用或覆盖不足，结果按降级模式展示。"
                ), refinement=refinement, ball_analysis=getattr(out, "ball_analysis", None),
            )
            from app.services.joint_basic_visuals import publish_joint_basic_visuals
            from app.services.joint_visual_checkpoint import save_joint_visual_checkpoint
            # Bind the checkpoint to the persisted run ID also on the first attempt.
            checkpoint_job = parent.model_copy(update={"jointRunId": run_id})
            if not getattr(settings, "enable_ball_reconstruction", True) and (
                    getattr(parent, "enablePoseInference", None) is True
                    or getattr(settings, "enable_pose_inference", False)
                    or getattr(settings, "enable_ball_detection", False)):
                save_joint_visual_checkpoint(job=checkpoint_job, result=result, storage=storage, videos=videos)
            publish_joint_basic_visuals(
                job=parent, result=result, storage=storage, settings=settings, videos=videos,
                reference_view_id=reference_view_id, cancellation_token=token,
                progress_callback=progress_callback,
            )
            if progress_callback:
                progress_callback(PipelineStageResult(
                    id="multiview-report", label="报告生成", status="active", progress=0,
                    detail="人物、骨架与二维球已完成，正在生成发球导航与报告",
                    started_at=datetime.now(UTC),
                ))
            _publish_joint_serve_candidates(
                job=parent, result=result, runtime=runtimes[reference_view_id],
                storage=storage, fps=fps, frame_count=frame_count,
            )
            result = storage.publicize_pipeline_result(result)
            storage.write_json(storage.output_json_path(parent.id), result.model_dump(mode="json"))

            # Debug Replay is rendered only after the authoritative result and
            # refinement artifacts are published. Rendering consumes persisted
            # trace evidence and must never change the analysis conclusion.
            if (
                getattr(parent, "debugTraceEnabled", False)
                and run_dir is not None
                and os.getenv("PICKLEBALL_JOINT_DEBUG_RENDER_ENABLED", "true").lower() not in {"0", "false", "no"}
            ):
                try:
                    trace_path = run_dir / JOINT_DEBUG_TRACE_FILENAME
                    trajectory_path = run_dir / "fused_player_trajectory.f1.v2.json"
                    if not trajectory_path.is_file():
                        trajectory_path = run_dir / "fused_player_trajectory.f0.v2.json"
                    render_joint_debug_artifacts(
                        JointDebugRenderInputs(
                            video_paths={view_id: video.path for view_id, video in videos.items()},
                            trace_path=trace_path,
                            trajectory_path=trajectory_path,
                            diagnostics_path=storage.fusion_diagnostics_json_path(parent.id),
                            canonical_frame_path=take_dir / "metadata" / "canonical_court_frame.json",
                            timing_mapping_path=take_dir / "timeline" / "sync_calibration.json",
                            output_video_path=storage.canonical_debug_video_path(parent.id, run_id),
                            summary_path=storage.joint_debug_summary_json_path(parent.id, run_id),
                            fps=max(1.0, fps / max(1, parent.frameStride)),
                        )
                    )
                except Exception as exc:  # noqa: BLE001 - debug is opt-in and non-blocking
                    logger.warning("joint debug replay render failed: %s", exc)
            self.store.update(parent.id, orchestrationStatus="completed" if result.status == "completed" else "failed")
            logger.info(
                "joint run 完成 run=%s globals=%s degraded=%s",
                run_id, out.diagnostics.get("global_player_count"), out.diagnostics.get("degraded"),
            )
            return result
        finally:
            for cap in captures.values():
                try:
                    cap.release()  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001
                    pass
