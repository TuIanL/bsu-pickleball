"""多视角分析协调器（multiview_coordinator）—— Parent/Source Job 编排。

对应 spec `multiview-analysis-orchestration`：

- `MultiViewAnalysisCoordinator.create_multiview_job`：创建 1 个 public Parent +
  2 个 dedicated internal child（`parentJobId` / `visibility=internal` / `analysisScope=full`）；
- 事件驱动推进：child terminal → Parent `waiting_sources → fusion_ready / fallback_ready / failed`；
- 启动对账 `reconcile_all`：修复 Parent/Child 依赖关系（与现有 zombie recovery 职责分离）；
- 取消/删除级联：取消 Parent 级联 owned child；删除 Parent 只删分析产物，不碰录制资产；
- MultiView preflight：创建前校验视频/标定/orientation/sync/P0 机位范围，不静默退化。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.exc import OperationalError

from app.schemas.analysis import (
    AnalysisDeleteResult,
    AnalysisJobCreate,
    AnalysisJobSummary,
    AnalysisStage,
    CanonicalFramePayload,
    SourceJobRef,
    ViewRunSummary,
)
from app.services.calibration_service import CalibrationService
from app.services.capture_storage_service import sync_calibration_path
from app.services.dual_camera_sync import summarize_frame_timing_sidecar
from app.services.job_orchestration import (
    JobStore,
    analysis_signature,
    compute_progress_from_stages,
    current_stage_from_stages,
    merge_stage_progress,
    stage_details_for,
)
from app.services.formal_segmentation_service import publish_reusable_segmentation
from app.services.analysis_progress import resolve_progress_mode
from app.services.multiview_acceptance import (
    repair_capture_track_video_indices,
    timing_sidecar_path,
)
from app.services.metric_court_scene_service import MetricCourtSceneService
from app.services.recording_source_service import (
    child_source, registered_bindings, select_candidate, snapshot_for, verify_parent,
)
from app.services.storage_service import StorageService
from app.services.sync_anchor_service import SyncAnchorAssetService, SyncAnchorNotFoundError
from app.services.video_service import video_service
from app.vision.multiview.court_frame import (
    load_canonical_court_frame,
    resolve_or_create_canonical_court_frame,
    validate_canonical_court_frame_compatibility,
)
from app.vision.multiview.sync import load_sync_calibration, resolve_sync_authority, validate_sync_authority

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"succeeded", "failed", "canceled", "interrupted"}
NON_TERMINAL_STATUSES = {"queued", "running"}


@dataclass(frozen=True)
class PreflightResult:
    """MultiView preflight 结果：不满足时返回结构化原因（不静默退化）。"""

    ok: bool
    issues: list[str] = field(default_factory=list)
    diagnostics: dict[str, object] = field(default_factory=dict)


class MultiviewPreflightError(ValueError):
    """Structured creation failure raised before any Parent/child is persisted."""

    def __init__(self, issues: list[str], diagnostics: dict[str, object] | None = None) -> None:
        self.issues = list(dict.fromkeys(issues))
        self.diagnostics = diagnostics or {}
        super().__init__("MultiView preflight failed: " + "; ".join(self.issues))


def validate_scene_view_provenance(scene, capture_take_id: str, views) -> list[str]:
    """Return independent scene/camera/video/image-size mismatch diagnostics."""
    issues: list[str] = []
    if scene.capture_take_id != capture_take_id:
        issues.append("scene calibration capture_take_id mismatch")
    if scene.status != "ready":
        issues.append(f"scene calibration status is not ready: {scene.status}")
    requested_view_ids = {view.viewId for view in views}
    scene_views = {view.view_id: view for view in scene.views}
    if set(scene_views) < requested_view_ids:
        issues.extend(
            f"scene calibration view missing: {view_id}"
            for view_id in sorted(requested_view_ids - set(scene_views))
        )
    for view in views:
        calibrated_view = scene_views.get(view.viewId)
        if calibrated_view is None:
            continue
        if calibrated_view.camera_id and calibrated_view.camera_id != (view.cameraId or view.viewId):
            issues.append(f"scene camera provenance mismatch for view {view.viewId}")
        if calibrated_view.video_id and calibrated_view.video_id != view.videoId:
            issues.append(f"scene video provenance mismatch for view {view.viewId}")
        if calibrated_view.image_width and view.imageWidth and calibrated_view.image_width != view.imageWidth:
            issues.append(f"scene image width mismatch for view {view.viewId}")
        if calibrated_view.image_height and view.imageHeight and calibrated_view.image_height != view.imageHeight:
            issues.append(f"scene image height mismatch for view {view.viewId}")
    return list(dict.fromkeys(issues))


def _view_stage_status(run: ViewRunSummary | None) -> str:
    if run is None or run.status in {"queued", "pending", "missing"}:
        return "pending"
    if run.status in {"succeeded", "completed"}:
        return "done"
    if run.status in {"failed", "canceled", "interrupted"}:
        if run.status == "interrupted":
            return "failed"
        return run.status
    return "active"


def _view_stage_event(
    stage_id: str,
    label: str,
    status: str,
    run: ViewRunSummary | None,
) -> AnalysisStage:
    _label, detail = stage_details_for("late_fusion_v1", stage_id)
    progress = run.progress if run is not None else 0
    if status in {"done", "skipped"}:
        progress = 100
    return AnalysisStage(
        id=stage_id,
        label=label or _label,
        status=status,
        detail=detail if run is None else f"{detail} · {run.stage}",
        progress=progress,
    )


def _check_capture_take_dir(capture_take_id: str) -> str | None:
    """解析 CaptureTake 的目录；不存在返回 None。"""
    try:
        from app.database import get_session_factory
        from app.models.capture_take import CaptureTake

        db = get_session_factory()()
        try:
            take = db.query(CaptureTake).filter(CaptureTake.id == capture_take_id).first()
            return take.session_dir if take and take.session_dir else None
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - DB 不可用时按目录缺失处理
        return None


def _restore_existing_canonical_input(
    payload: AnalysisJobCreate,
    take_dir: str | None,
) -> AnalysisJobCreate:
    """复用 take 已有 canonical frame，避免普通重试被当成重定义。

    ``canonicalFrame`` 为空表示调用方没有发起新的物理朝向 revision；此时
    endpoint definition 与每路 orientation 都由 take-scoped ccf_* 只读恢复。
    真正的朝向变更仍可通过显式 canonicalFrame/revision 走原有冲突保护。
    """
    mv = payload.multiview
    if mv is None or mv.canonicalFrame is not None or not take_dir:
        return payload
    existing = load_canonical_court_frame(take_dir)
    if existing is None:
        return payload
    views = [
        view.model_copy(update={
            "courtOrientation": existing.orientation_by_view.get(view.viewId, view.courtOrientation),
        })
        for view in mv.views
    ]
    restored_mv = mv.model_copy(update={
        "views": views,
        "canonicalFrame": CanonicalFramePayload(
            endA=existing.end_a_definition,
            endB=existing.end_b_definition,
        ),
    })
    return payload.model_copy(update={"multiview": restored_mv})


def preflight_multiview(
    payload: AnalysisJobCreate,
    *,
    storage: StorageService | None = None,
) -> PreflightResult:
    """分析创建前校验输入契约；任一不满足即失败（不静默退化）。

    检查：CaptureTake 存在 → 双视频可用 → 双标定可用 → 双 orientation 已声明
    → `sync_calibration.json` 可用 → 两机位属 P0 axis-preserving 范围。
    """
    storage = storage or StorageService()
    mv = payload.multiview
    if mv is None:
        return PreflightResult(ok=False, issues=["multiview payload missing"])
    if not payload.metadata.capture_take_id:
        return PreflightResult(ok=False, issues=["capture_take_id required for multiview analysis"])
    if len(mv.views) < 2:
        return PreflightResult(ok=False, issues=["at least two views required"])
    if mv.sceneCalibrationMode == "metric" and mv.sceneCalibrationRevision is None:
        return PreflightResult(ok=False, issues=["metric scene calibration revision required"])
    if (payload.clipStartMs is None) != (payload.clipEndMs is None):
        return PreflightResult(ok=False, issues=["clipStartMs and clipEndMs must be provided together"])
    if payload.clipStartMs is not None and payload.clipEndMs is not None:
        if payload.clipStartMs < 0 or payload.clipEndMs <= payload.clipStartMs:
            return PreflightResult(
                ok=False,
                issues=[f"invalid analysis window: [{payload.clipStartMs}, {payload.clipEndMs})"],
            )

    take_dir = _check_capture_take_dir(payload.metadata.capture_take_id)
    if not take_dir:
        return PreflightResult(
            ok=False,
            issues=[
                f"CaptureTake not found or missing session_dir: capture_take_id={payload.metadata.capture_take_id}"
            ],
        )

    payload = _restore_existing_canonical_input(payload, take_dir)
    mv = payload.multiview
    assert mv is not None

    issues: list[str] = []
    diagnostics: dict[str, object] = {}
    scene = None
    if mv.sceneCalibrationMode == "metric":
        try:
            scene = MetricCourtSceneService(storage).get_revision(
                take_dir,
                mv.sceneCalibrationRevision or 0,
            )
        except (FileNotFoundError, ValueError):
            issues.append(
                f"scene calibration revision unavailable: capture_take_id={payload.metadata.capture_take_id} "
                f"revision={mv.sceneCalibrationRevision}"
            )
        if scene is not None:
            requested_view_ids = {view.viewId for view in mv.views}
            declared_view_ids = set(mv.sceneViewIds) if mv.sceneViewIds else requested_view_ids
            if declared_view_ids != requested_view_ids:
                issues.append("scene calibration view coverage mismatch")
            issues.extend(validate_scene_view_provenance(scene, payload.metadata.capture_take_id, mv.views))
            scene_views = {view.view_id: view for view in scene.views}
            diagnostics["scene_calibration"] = {
                "revision": scene.revision,
                "status": scene.status,
                "view_ids": sorted(scene_views),
            }
    require_manual_sync = mv.executionMode == "joint_tracking_v2"
    acceptance_run = require_manual_sync and bool(mv.debugTraceEnabled)
    sync_status = None
    try:
        from app.database import get_session_factory

        db = get_session_factory()()
        try:
            sync_status = SyncAnchorAssetService(db).status(
                payload.metadata.capture_take_id,
                require_manual=require_manual_sync,
            )
        finally:
            db.close()
    except (SyncAnchorNotFoundError, OperationalError, OSError, ValueError):
        # Historical unit fixtures may only provide a timeline directory. The
        # legacy file-level authority checks below remain their compatibility path.
        sync_status = None
    if sync_status is not None:
        diagnostics["sync_anchor_status"] = sync_status.model_dump(mode="json")
        if not sync_status.analysis_allowed:
            issues.extend(f"sync anchor preflight {code}: {code}" for code in sync_status.reason_codes)
    timing_authority_by_camera: dict[str, str] = {}
    for view in mv.views:
        video = video_service.get_video(view.videoId)
        if video is None:
            issues.append(f"video not available for view {view.viewId} (videoId={view.videoId})")
            timing_authority_by_camera[view.cameraId or view.viewId] = "missing"
        elif acceptance_run:
            media = Path(video.path)
            sidecar = timing_sidecar_path(media)
            try:
                summary = summarize_frame_timing_sidecar(
                    sidecar,
                    media_path=media,
                    require_bound_path=True,
                )
                timing_authority_by_camera[view.cameraId or view.viewId] = "source_pts"
                diagnostics.setdefault("timing", {})[view.viewId] = summary
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                timing_authority_by_camera[view.cameraId or view.viewId] = "missing"
                issues.append(
                    f"timing sidecar unavailable for view {view.viewId}: "
                    f"expected={sidecar}; reason={exc}"
                )
        if CalibrationService().get_calibration(view.calibrationId) is None:
            issues.append(f"calibration not available for view {view.viewId} (calibrationId={view.calibrationId})")
        if view.courtOrientation is None:
            issues.append(f"court_orientation not declared for view {view.viewId}")

    view_by_id = {view.viewId: view for view in mv.views}
    if mv.referenceViewId not in view_by_id:
        issues.append(f"reference view not found: {mv.referenceViewId}")

    # 双摄同步校准：报告解析路径 + timeline 目录内容，便于精准定位
    sync_path = sync_calibration_path(take_dir)
    timeline_dir = sync_path.parent
    if not sync_path.exists():
        timeline_entries = (
            sorted(p.name for p in timeline_dir.iterdir()) if timeline_dir.is_dir() else []
        )
        issues.append(
            "sync_calibration.json unavailable (双摄同步信息不可用): "
            f"take_dir={take_dir!s}; 期望路径={sync_path!s} (exists={sync_path.exists()}); "
            f"timeline 目录存在={timeline_dir.is_dir()}; timeline 内容={timeline_entries or '(空/缺失)'}; "
            f"请运行生成命令: python scripts/generate_dual_camera_sync.py --take {payload.metadata.capture_take_id}"
        )
    else:
        sync = load_sync_calibration(take_dir)
        reference_view = view_by_id.get(mv.referenceViewId)
        secondary_view = next((view for view in mv.views if view.viewId != mv.referenceViewId), None)
        if reference_view is not None and secondary_view is not None:
            # 运行期仍执行严格 authority 校验；损坏/旧格式文件在这里保留历史
            # "文件存在即可创建" 兼容性，执行器会进入结构化 job-level fallback。
            if sync is not None:
                authority = validate_sync_authority(
                    sync,
                    reference_camera_id=reference_view.cameraId or reference_view.viewId,
                    secondary_camera_id=secondary_view.cameraId or secondary_view.viewId,
                    require_authoritative_calibration=(
                        mv.executionMode == "joint_tracking_v2" and bool(mv.debugTraceEnabled)
                    ),
                )
                issues.extend(f"sync authority {issue.code}: {issue.message}" for issue in authority.issues)
                if acceptance_run:
                    resolution = resolve_sync_authority(
                        sync,
                        reference_camera_id=reference_view.cameraId or reference_view.viewId,
                        secondary_camera_id=secondary_view.cameraId or secondary_view.viewId,
                        timing_authority_by_view=timing_authority_by_camera,
                        require_authoritative_calibration=True,
                    )
                    diagnostics["sync_authority"] = {
                        "execution_mode": resolution.execution_mode,
                        "sync_quality": resolution.sync_quality,
                        "authoritative_joint_eligible": resolution.authoritative_joint_eligible,
                        "reason_codes": list(resolution.reason_codes),
                    }
                    if not resolution.authoritative_joint_eligible:
                        issues.extend(f"sync authority gate: {code}" for code in resolution.reason_codes)

    if take_dir and not issues:
        frame = mv.canonicalFrame
        end_a = frame.endA if frame is not None else "end_a"
        end_b = frame.endB if frame is not None else "end_b"
        orientations = {
            view.viewId: view.courtOrientation
            for view in mv.views
            if view.courtOrientation is not None
        }
        try:
            conflict = validate_canonical_court_frame_compatibility(
                load_canonical_court_frame(take_dir),
                capture_take_id=payload.metadata.capture_take_id,
                end_a_definition=end_a,
                end_b_definition=end_b,
                orientation_by_view=orientations,
            )
            if conflict:
                issues.append(f"canonical frame conflict: {conflict}")
                return PreflightResult(ok=False, issues=issues)
            resolve_or_create_canonical_court_frame(
                take_dir,
                payload.metadata.capture_take_id,
                end_a,
                end_b,
                orientation_by_view=orientations,
            )
        except ValueError as exc:
            issues.append(f"canonical frame conflict: {exc}")

    if issues:
        return PreflightResult(ok=False, issues=list(dict.fromkeys(issues)), diagnostics=diagnostics)
    return PreflightResult(ok=True, issues=[], diagnostics=diagnostics)


class MultiViewAnalysisCoordinator:
    """Parent ↔ Source Job A/B ↔ MultiViewFusionRun 的编排者。"""

    def __init__(
        self,
        store: JobStore,
        storage: StorageService | None = None,
    ) -> None:
        self.store = store
        self.storage = storage or StorageService()

    # ---- 创建 ---------------------------------------------------------------

    def _resolve_sync_session_id(self, capture_take_id: str) -> str | None:
        """从 CaptureTake 解析其源 sync 录制会话 id（仅 sync_recording 类型）。"""
        try:
            from app.database import get_session_factory
            from app.models.capture_take import CaptureTake

            db = get_session_factory()()
            try:
                take = db.query(CaptureTake).filter(CaptureTake.id == capture_take_id).first()
                if take is not None and str(take.source_session_type) == "sync_recording":
                    return take.source_session_id
                return None
            finally:
                db.close()
        except Exception:  # noqa: BLE001 - DB 不可用时按无法推导处理
            return None

    def _repair_authoritative_capture_inputs(self, capture_take_id: str) -> dict[str, object]:
        """Repair persisted CaptureTrack references before a visual acceptance run."""
        take_dir = _check_capture_take_dir(capture_take_id)
        if not take_dir:
            return {
                "ok": False,
                "issues": [f"CaptureTake session_dir unavailable: {capture_take_id}"],
            }
        try:
            from app.database import get_session_factory

            db = get_session_factory()()
            try:
                result = repair_capture_track_video_indices(db, capture_take_id, take_dir)
                if result.get("ok"):
                    db.commit()
                else:
                    db.rollback()
                return result
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001 - preflight reports the exact repair blocker
            logger.warning("authoritative CaptureTrack repair failed take=%s: %s", capture_take_id, exc)
            return {"ok": False, "issues": [f"CaptureTrack repair failed: {exc}"]}

    def _ensure_sync_calibration(self, capture_take_id: str) -> bool:
        """若 take 缺 sync_calibration.json，尝试从录制时序自动推导并写入（degraded）。

        幂等：文件已存在则直接通过；无法推导（非双摄 / 无会话 / 无时序元数据）返回 False，
        留给 preflight 报详细原因。手动锚点（authoritative good）脚本仍可覆盖该文件。
        """
        take_dir = _check_capture_take_dir(capture_take_id)
        if not take_dir:
            return False
        sync_path = sync_calibration_path(take_dir)
        session_id = self._resolve_sync_session_id(capture_take_id)
        session = None
        if session_id:
            try:
                from app.camera.sync_recorder_service import sync_recording_service

                session = sync_recording_service.get_session(session_id)
            except Exception as exc:  # noqa: BLE001 - 会话恢复失败交给 preflight 诊断
                logger.warning("读取双摄会话用于同步校准恢复失败 take=%s: %s", capture_take_id, exc)

        expected_reference_id: str | None = None
        expected_secondary_id: str | None = None
        if session is not None:
            slots = getattr(session, "camera_slots", {}) or {}

            def slot_camera_id(slot_name: str) -> str | None:
                slot = slots.get(slot_name) if isinstance(slots, dict) else None
                value = getattr(slot, "camera_id", None)
                if value is None and isinstance(slot, dict):
                    value = slot.get("camera_id")
                return str(value) if value else None

            expected_reference_id = slot_camera_id("cam_1")
            expected_secondary_id = slot_camera_id("cam_2")

        if sync_path.exists():
            # 已有手工/锚点校准属于用户明确提供的 authority，保持严格失败语义；
            # 只有旧的自动降级产物允许按当前会话真实 camera identity 重建。
            if expected_reference_id and expected_secondary_id:
                existing = load_sync_calibration(take_dir)
                if existing is not None:
                    authority = validate_sync_authority(
                        existing,
                        reference_camera_id=expected_reference_id,
                        secondary_camera_id=expected_secondary_id,
                    )
                    if authority.valid:
                        return True
                try:
                    raw = json.loads(sync_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    raw = {}
                if raw.get("source") != "auto_degraded_from_recording_timing":
                    return True
            else:
                return True

        if not session_id or session is None:
            return False
        try:
            from app.services.dual_camera_sync import derive_sync_calibration_from_segment_timing

            payload = derive_sync_calibration_from_segment_timing(session.segments)
        except Exception as exc:  # noqa: BLE001 - 推导失败按无法推导处理
            logger.warning("自动推导双摄同步校准失败 take=%s: %s", capture_take_id, exc)
            return False
        sync_path.parent.mkdir(parents=True, exist_ok=True)
        self.storage.write_json_atomic(sync_path, payload)
        logger.info("自动生成 degraded 双摄同步校准 take=%s → %s", capture_take_id, sync_path)
        return True

    def _map_clip_to_view(
        self,
        take_dir: str,
        view_id: str,
        start_ms: int | None,
        end_ms: int | None,
        *,
        strict: bool = False,
    ) -> tuple[int | None, int | None]:
        """把 take 公共时间轴的 clip 窗口换算到指定视图的媒体时间轴。

        公共时间轴 = reference 视图（cam_1）媒体时间轴；secondary 用 sync 校准
        `cam_time = offset + rate * reference_time` 换算。窗口启用时缺少
        authority 必须显式失败，不能把 secondary 静默放回全视频。
        """
        if start_ms is None or end_ms is None:
            return start_ms, end_ms
        try:
            from app.services.dual_camera_sync import map_reference_time
            from app.vision.multiview.sync import load_sync_calibration

            sync = load_sync_calibration(take_dir)
            cal = sync.mapping_for(view_id) if sync is not None else None
            if cal is None:
                if cal is None and strict:
                    raise ValueError(f"analysis window cannot map to view {view_id}: sync mapping unavailable")
                if cal is None:
                    return start_ms, end_ms
            new_start = int(round(map_reference_time(cal, start_ms / 1000.0) * 1000.0))
            new_end = int(round(map_reference_time(cal, end_ms / 1000.0) * 1000.0))
            if new_end <= new_start:
                raise ValueError(f"analysis window maps to non-positive range for view {view_id}")
            return max(0, new_start), max(0, new_end)
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001 - 保留结构化窗口错误，不静默全片
            logger.warning("clip 换算到视图 %s 失败: %s", view_id, exc)
            raise ValueError(f"analysis window mapping failed for view {view_id}: {exc}") from exc

    @staticmethod
    def _view_dicts(mv) -> list[dict[str, object]]:
        """Freeze the requested CaptureTake views on the Parent.

        The segmentation prerequisite may finish after a process restart, so
        child creation must not depend on the original HTTP request object.
        """
        return [view.model_dump(mode="json") for view in mv.views]

    @staticmethod
    def _build_joint_inputs(mv, take_dir: str | None) -> list[dict[str, object]]:
        """Build restart-safe joint inputs from the frozen view contract."""
        sync_manifest = load_sync_calibration(take_dir) if take_dir else None
        inputs: list[dict[str, object]] = []
        for view in mv.views:
            mapping = (
                sync_manifest.mapping_for(view.cameraId or view.viewId)
                if sync_manifest is not None and view.viewId != mv.referenceViewId
                else None
            )
            inputs.append(
                {
                    "cameraSlot": view.viewId,
                    "captureTrackId": "",
                    "cameraId": view.cameraId or view.viewId,
                    "videoId": view.videoId,
                    "calibrationId": view.calibrationId,
                    "courtOrientation": view.courtOrientation,
                    "imageWidth": view.imageWidth,
                    "imageHeight": view.imageHeight,
                    "sceneCalibrationRevision": mv.sceneCalibrationRevision,
                    "sceneCalibrationMode": mv.sceneCalibrationMode,
                    "sourceTimestampOffsetMs": 0.0 if view.viewId == mv.referenceViewId else float(getattr(mapping, "offset_ms", 0.0)),
                    "sourceTimestampRate": 1.0 if view.viewId == mv.referenceViewId else float(getattr(mapping, "rate", 1.0)),
                    "sourceTimestampMappingStatus": "available" if view.viewId == mv.referenceViewId or mapping is not None else "unavailable",
                }
            )
        return inputs

    def _create_late_children_after_segmentation(
        self,
        parent: AnalysisJobSummary,
    ) -> AnalysisJobSummary:
        """Create late-fusion children exactly once after a valid plan exists."""
        if parent.sourceJobs:
            return parent
        if parent.canonicalStatus in TERMINAL_STATUSES:
            return parent
        if not parent.multiviewViews:
            raise ValueError(f"Parent {parent.id} has no frozen multiview view contract")

        from app.schemas.analysis import MultiViewViewPayload

        views = [MultiViewViewPayload.model_validate(item) for item in parent.multiviewViews]
        take_dir = _check_capture_take_dir(parent.metadata.capture_take_id)
        refs: list[SourceJobRef] = []
        created_children: dict[str, AnalysisJobSummary] = {}
        for view in views:
            child_metadata = parent.metadata.model_copy(
                update={
                    "fileName": f"{parent.metadata.capture_take_id}_{view.viewId}.mp4",
                    "videoId": view.videoId,
                    "camera_slot": view.viewId,
                    "camera_id": view.cameraId or view.viewId,
                }
            )
            child_start, child_end = parent.clipStartMs, parent.clipEndMs
            if view.viewId != parent.referenceViewId and take_dir and child_start is not None:
                child_start, child_end = self._map_clip_to_view(
                    take_dir,
                    view.cameraId or view.viewId,
                    child_start,
                    child_end,
                    strict=True,
                )
            child_payload = AnalysisJobCreate(
                metadata=child_metadata,
                videoId=view.videoId,
                calibrationId=view.calibrationId,
                frameStride=parent.frameStride,
                sourceFps=parent.sourceFps or parent.metadata.sourceFps,
                priority=parent.priority,
                clipStartMs=child_start,
                clipEndMs=child_end,
                enableModelInference=parent.enableModelInference,
                enablePoseInference=parent.enablePoseInference,
                useRallyContext=(parent.rallyContextMode == "new"),
                analysisKind="single_view",
                segmentationRequired=False,
            )
            child = self.store.create_job(
                child_payload, source=child_source(parent, view), location_parent=parent,
            )
            child = self.store.update(
                child.id,
                parentJobId=parent.id,
                visibility="internal",
                analysisScope="full",
                segmentationRunId=parent.segmentationRunId,
                windowPlanHash=parent.windowPlanHash,
                segmentationStatus=parent.segmentationStatus,
            ) or child
            created_children[view.viewId] = child
            refs.append(
                SourceJobRef(
                    cameraSlot=view.viewId,
                    jobId=child.id,
                    cameraId=view.cameraId or view.viewId,
                    courtOrientation=view.courtOrientation,
                )
            )

        view_runs = {
            ref.cameraSlot: ViewRunSummary(status="queued", stage="queue", progress=10)
            for ref in refs
        }
        updates: dict[str, object] = {
            "sourceJobs": refs,
            "orchestrationStatus": "waiting_sources",
            "viewRuns": view_runs,
        }
        reference_child = created_children.get(parent.referenceViewId or "")
        if reference_child is not None:
            updates["videoId"] = reference_child.videoId
            updates["calibrationId"] = reference_child.calibrationId
        updated = self.store.update(parent.id, **updates)
        return updated or parent

    def create_multiview_job(
        self,
        payload: AnalysisJobCreate,
        *,
        context_plan: dict[str, object] | None = None,
    ) -> AnalysisJobSummary:
        """创建 1 个 public Parent + 每个 view 一个 dedicated internal child。"""
        payload = _restore_existing_canonical_input(
            payload,
            _check_capture_take_dir(payload.metadata.capture_take_id),
        )
        sync_calibration_revision: int | None = None
        require_manual_sync = bool(
            payload.multiview and payload.multiview.executionMode == "joint_tracking_v2"
        )
        try:
            from app.database import get_session_factory

            db = get_session_factory()()
            try:
                status = SyncAnchorAssetService(db).status(
                    payload.metadata.capture_take_id,
                    require_manual=require_manual_sync,
                )
            finally:
                db.close()
            if not status.analysis_allowed:
                raise MultiviewPreflightError(
                    [
                        f"sync anchor preflight {code}: sync anchor confirmation is required"
                        for code in status.reason_codes
                    ],
                    {"sync_anchor_status": status.model_dump(mode="json")},
                )
            sync_calibration_revision = status.revision
        except (SyncAnchorNotFoundError, OperationalError):
            # The existing file-level preflight below remains the compatibility
            # path for legacy fixtures and imported takes without a DB row.
            pass
        if (
            payload.multiview
            and payload.multiview.executionMode == "joint_tracking_v2"
            and payload.multiview.debugTraceEnabled
        ):
            repair = self._repair_authoritative_capture_inputs(payload.metadata.capture_take_id)
            if not repair.get("ok"):
                raise ValueError("Authoritative CaptureTrack preflight failed: " + "; ".join(
                    str(issue) for issue in repair.get("issues", [])
                ))
        # 真实双摄 take 缺 sync 时自动推导 degraded 校准（幂等），消除逐 take 手工生成摩擦
        self._ensure_sync_calibration(payload.metadata.capture_take_id)
        result = preflight_multiview(payload, storage=self.storage)
        if not result.ok:
            raise MultiviewPreflightError(result.issues, result.diagnostics)

        mv = payload.multiview
        assert mv is not None
        reference_view = next((view for view in mv.views if view.viewId == mv.referenceViewId), None)
        if reference_view is None:
            raise ValueError(f"MultiView reference view not found: {mv.referenceViewId}")

        # 分析窗口在 take 公共时间轴（= reference 视图媒体时间轴）。
        # secondary 视图用 sync 校准换算到它自己的媒体时间轴，保证两路取同一物理窗口。
        clip_start_ms = payload.clipStartMs
        clip_end_ms = payload.clipEndMs
        take_dir = _check_capture_take_dir(payload.metadata.capture_take_id)
        if (
            clip_start_ms is not None
            and clip_end_ms is not None
            and take_dir
            and mv.executionMode == "late_fusion_v1"
        ):
            # 在创建 Parent/child 之前验证所有 secondary 映射，避免先落盘
            # 一个无法执行的半成品任务后才发现窗口无法换算。
            for view in mv.views:
                if view.viewId != mv.referenceViewId:
                    self._map_clip_to_view(
                        take_dir, view.cameraId or view.viewId, clip_start_ms, clip_end_ms, strict=True
                    )

        registration = verify_parent(payload, reference_view)
        source = snapshot_for(registration, reference_view.videoId, registered_bindings(registration))
        payload = payload.model_copy(update={"metadata": payload.metadata.model_copy(
            update={"recording_session_id": registration.session_id})})
        parent_payload = AnalysisJobCreate(
            recording_session_id=registration.session_id,
            metadata=payload.metadata,
            # Parent 也要携带参考机位的真实输入，避免在 JobStore 初始化时被标记为 demo。
            # Parent 结果虽然由多视角 Composer 生成，但前端仍依赖这些字段判断真实任务。
            videoId=reference_view.videoId,
            calibrationId=reference_view.calibrationId,
            analysisKind="multiview",
            clipStartMs=clip_start_ms,
            clipEndMs=clip_end_ms,
            frameStride=payload.frameStride,
            sourceFps=payload.sourceFps or payload.metadata.sourceFps,
            priority=payload.priority,
            enableModelInference=payload.enableModelInference,
            enablePoseInference=payload.enablePoseInference,
            useRallyContext=payload.useRallyContext,
            requestNewVersion=payload.requestNewVersion,
            multiview=mv,
            segmentationRequired=payload.segmentationRequired,
        )

        # Parent 也是一个真实的分析提交，必须和 single-view 一样按最终
        # canonical input + configuration 签名去重。尤其是双摄的 context
        # hash 要参与签名，否则同一媒体在名册/回合上下文不同时可能错误复用
        # 旧 Parent。显式 requestNewVersion 仍然允许用户创建新版本。
        roster_hash = context_plan.get("roster_hash") if context_plan else None
        context_input_hash = context_plan.get("context_input_hash") if context_plan else None
        input_signature, config_signature = analysis_signature(
            parent_payload,
            roster_hash=roster_hash if isinstance(roster_hash, str) else None,
            context_input_hash=context_input_hash if isinstance(context_input_hash, str) else None,
        )
        existing = select_candidate(
            self.store.find_all_by_signature(input_signature, config_signature), source,
        )
        if existing is not None and not parent_payload.requestNewVersion:
            return existing

        context_kwargs: dict[str, object] = {}
        if context_plan:
            context_kwargs = {
                "roster_hash": context_plan.get("roster_hash"),
                "context_input_hash": context_plan.get("context_input_hash"),
                # context_set_hash includes the final Job id.  The Parent id is
                # allocated by create_job, so it must be written only after the
                # context row is persisted with that id below.
                "context_set_hash": None,
                "context_status": None,
            }
        parent = self.store.create_job(parent_payload, source=source, registration=registration,
                                       previous=existing, **context_kwargs)

        # Parent id 只有在 JobStore 分配后才存在；现在才把预计算的、无副作用
        # context plan 固化到该 Parent。这样签名先包含 context，持久化又不会
        # 留下绑定到不存在 Job 的孤儿记录。
        if context_plan:
            try:
                from app.database import get_session_factory
                from app.services.analysis_rally_context_service import persist_context_binding

                context_db = get_session_factory()()
                try:
                    persisted = persist_context_binding(
                        context_db,
                        job_id=parent.id,
                        plan=context_plan,
                    )
                    context_db.commit()
                finally:
                    context_db.close()
                parent = self.store.update(
                    parent.id,
                    rosterSnapshotHash=persisted.get("roster_hash"),
                    rosterStatus=persisted.get("roster_status"),
                    analysisRallyContextSetHash=persisted.get("context_set_hash"),
                    analysisRallyContextStatus=persisted.get("context_status"),
                ) or parent
            except Exception:
                logger.exception("Unable to persist frozen rally context for multiview Parent %s", parent.id)
                parent = self.store.update(
                    parent.id,
                    rosterSnapshotHash=None,
                    rosterStatus="unavailable",
                    analysisRallyContextSetHash=None,
                    analysisRallyContextStatus="unavailable",
                ) or parent

        frame_payload = mv.canonicalFrame
        canonical_frame = resolve_or_create_canonical_court_frame(
            take_dir,
            payload.metadata.capture_take_id,
            frame_payload.endA if frame_payload is not None else "end_a",
            frame_payload.endB if frame_payload is not None else "end_b",
            orientation_by_view={
                view.viewId: view.courtOrientation
                for view in mv.views
                if view.courtOrientation is not None
            },
        )

        frozen_views = self._view_dicts(mv)
        # Formal flow: the Parent owns a queued prerequisite.  The Parent is
        # intentionally not runnable until that job publishes an immutable plan.
        if parent.segmentationRequired:
            joint_inputs = (
                self._build_joint_inputs(mv, take_dir)
                if mv.executionMode == "joint_tracking_v2"
                else []
            )
            prerequisite_payload = AnalysisJobCreate(
                metadata=payload.metadata,
                videoId=reference_view.videoId,
                calibrationId=reference_view.calibrationId,
                analysisKind="multiview",
                clipStartMs=clip_start_ms,
                clipEndMs=clip_end_ms,
                frameStride=payload.frameStride,
                sourceFps=payload.sourceFps or payload.metadata.sourceFps,
                priority=payload.priority,
                enableModelInference=payload.enableModelInference,
                enablePoseInference=payload.enablePoseInference,
                useRallyContext=payload.useRallyContext,
                multiview=mv,
                segmentationRequired=True,
            )
            reused_run = None
            try:
                from app.core.config import get_settings
                from app.database import get_session_factory
                from app.services.job_orchestration import _formal_segmentation_provenance

                provenance = _formal_segmentation_provenance(payload)
                reuse_db = get_session_factory()()
                try:
                    reused_run = publish_reusable_segmentation(
                        reuse_db,
                        storage=self.storage,
                        capture_take_id=payload.metadata.capture_take_id or "",
                        planning_job_id=parent.id,
                        input_fingerprint=analysis_signature(prerequisite_payload)[0],
                        sync_calibration_revision=sync_calibration_revision,
                        profile=get_settings().match_state_segmentation_required_profile,
                        package_sha256=str(provenance.get("packageSha256") or "unavailable"),
                        weights_sha256=str(provenance.get("weightsSha256") or "unavailable"),
                        decoder_sha256=str(provenance.get("decoderSha256") or "unavailable"),
                        allow_take_scoped_reuse=True,
                        clip_start_ms=clip_start_ms,
                        clip_end_ms=clip_end_ms,
                    )
                finally:
                    reuse_db.close()
            except Exception:
                logger.exception("Unable to inspect reusable segmentation for Parent %s", parent.id)
            if reused_run is not None:
                mode = resolve_progress_mode(parent.analysisKind, parent.executionMode, True)
                label, detail = stage_details_for(mode, "segment")
                stages = merge_stage_progress(
                    parent.stages,
                    AnalysisStage(id="segment", label=label, status="done", detail="已复用冻结的回合窗口计划", progress=100),
                    mode=mode,
                )
                updates: dict[str, object] = {
                    "multiviewViews": frozen_views,
                    "jointViewInputs": joint_inputs,
                    "segmentationPrerequisiteJobId": None,
                    "segmentationRunId": reused_run.id,
                    "windowPlanHash": reused_run.window_plan_hash,
                    "segmentationStatus": reused_run.status.value,
                    "segmentationArtifactRef": self.storage.logical_artifact_reference(
                        parent.id,
                        self.storage.formal_segmentation_artifact_path(parent.id, payload.metadata.capture_take_id),
                    ),
                    "stages": stages,
                    "stage": "segment",
                    "progress": compute_progress_from_stages(stages, mode=mode, previous_progress=parent.progress),
                    "referenceViewId": mv.referenceViewId,
                    "canonicalFrameId": canonical_frame.frame_id,
                    "syncCalibrationRevision": sync_calibration_revision,
                    "sceneCalibrationRevision": mv.sceneCalibrationRevision,
                    "sceneCalibrationMode": mv.sceneCalibrationMode,
                    "sceneCalibrationStatus": "ready" if mv.sceneCalibrationMode == "metric" else "missing",
                    "sourceJobs": [],
                }
                if mv.executionMode == "joint_tracking_v2":
                    updates["orchestrationStatus"] = "joint_ready"
                    updates["viewRuns"] = {
                        str(item.get("cameraSlot")): ViewRunSummary(status="queued", stage="queue", progress=10)
                        for item in joint_inputs if item.get("cameraSlot")
                    }
                    parent = self.store.update(parent.id, **updates) or parent
                else:
                    updates["orchestrationStatus"] = "waiting_sources"
                    parent = self.store.update(parent.id, **updates) or parent
                    self._create_late_children_after_segmentation(parent)
                    parent = self.store.get(parent.id) or parent
                logger.info("复用正式回合切分 %s → Parent %s", reused_run.id, parent.id)
                return parent
            prerequisite = self.store.create_job(prerequisite_payload, source=source, registration=registration)
            prerequisite = self.store.update(
                prerequisite.id,
                parentJobId=parent.id,
                visibility="internal",
                analysisScope="perception",
                jobRole="segmentation_prerequisite",
                orchestrationStatus="none",
                syncCalibrationRevision=sync_calibration_revision,
            ) or prerequisite
            parent_updates: dict[str, object] = {
                "multiviewViews": frozen_views,
                "jointViewInputs": joint_inputs,
                "segmentationPrerequisiteJobId": prerequisite.id,
                "orchestrationStatus": "waiting_segmentation",
                "referenceViewId": mv.referenceViewId,
                "canonicalFrameId": canonical_frame.frame_id,
                "syncCalibrationRevision": sync_calibration_revision,
                "sceneCalibrationRevision": mv.sceneCalibrationRevision,
                "sceneCalibrationMode": mv.sceneCalibrationMode,
                "sceneCalibrationStatus": "ready" if mv.sceneCalibrationMode == "metric" else "missing",
                "sourceJobs": [],
            }
            parent = self.store.update(parent.id, **parent_updates) or parent
            logger.info("创建正式双摄 Parent %s → segmentation prerequisite %s", parent.id, prerequisite.id)
            return parent

        # joint_tracking_v2（legacy/non-formal）:不创建 AnalysisJob children,
        # 直接持久化 jointViewInputs → joint_ready。
        if mv.executionMode == "joint_tracking_v2":
            joint_inputs = self._build_joint_inputs(mv, take_dir)
            joint_view_runs = {
                view.viewId: ViewRunSummary(status="queued", stage="queue", progress=10) for view in mv.views
            }
            joint_updates: dict[str, object] = {
                "executionMode": "joint_tracking_v2",
                "debugTraceEnabled": bool(mv.debugTraceEnabled),
                "jointViewInputs": joint_inputs,
                "sourceJobs": [],
                "referenceViewId": mv.referenceViewId,
                "analysisScope": None,
                "orchestrationStatus": "joint_ready",
                "viewRuns": joint_view_runs,
                "canonicalFrameId": canonical_frame.frame_id,
                "syncCalibrationRevision": sync_calibration_revision,
                "sceneCalibrationRevision": mv.sceneCalibrationRevision,
                "sceneCalibrationMode": mv.sceneCalibrationMode,
                "sceneCalibrationStatus": (
                    "ready" if mv.sceneCalibrationMode == "metric" else "missing"
                ),
            }
            ref_view = next((v for v in mv.views if v.viewId == mv.referenceViewId), None)
            if ref_view is not None:
                joint_updates["videoId"] = ref_view.videoId
                joint_updates["calibrationId"] = ref_view.calibrationId
            parent = self.store.update(parent.id, **joint_updates)
            logger.info("创建 joint Parent %s（executionMode=joint_tracking_v2, 无 child）", parent.id)
            return parent

        refs: list[SourceJobRef] = []
        created_children: dict[str, AnalysisJobSummary] = {}
        for view in mv.views:
            child_metadata = payload.metadata.model_copy(
                update={
                    "fileName": f"{payload.metadata.capture_take_id}_{view.viewId}.mp4",
                    "videoId": view.videoId,
                    "camera_slot": view.viewId,
                    "camera_id": view.cameraId or view.viewId,
                }
            )
            child_clip_start, child_clip_end = clip_start_ms, clip_end_ms
            if view.viewId != mv.referenceViewId and take_dir and clip_start_ms is not None:
                child_clip_start, child_clip_end = self._map_clip_to_view(
                    take_dir, view.cameraId or view.viewId, clip_start_ms, clip_end_ms, strict=True
                )
            child_payload = AnalysisJobCreate(
                metadata=child_metadata,
                videoId=view.videoId,
                calibrationId=view.calibrationId,
                frameStride=payload.frameStride,
                sourceFps=payload.sourceFps or payload.metadata.sourceFps,
                priority=payload.priority,
                clipStartMs=child_clip_start,
                clipEndMs=child_clip_end,
                enableModelInference=payload.enableModelInference,
                enablePoseInference=payload.enablePoseInference,
                useRallyContext=payload.useRallyContext,
                analysisKind="single_view",
            )
            child = self.store.create_job(
                child_payload, source=child_source(parent, view), location_parent=parent,
            )
            self.store.update(
                child.id,
                parentJobId=parent.id,
                visibility="internal",
                analysisScope="full",
            )
            created_children[view.viewId] = child
            refs.append(
                SourceJobRef(
                    cameraSlot=view.viewId,
                    jobId=child.id,
                    cameraId=view.cameraId or view.viewId,
                    courtOrientation=view.courtOrientation,
                )
            )

        view_runs = {
            ref.cameraSlot: ViewRunSummary(status="queued", stage="queue", progress=10) for ref in refs
        }
        parent_updates: dict[str, object] = {
            "sourceJobs": refs,
            "referenceViewId": mv.referenceViewId,
            "analysisScope": None,
            "orchestrationStatus": "waiting_sources",
            "viewRuns": view_runs,
            "canonicalFrameId": canonical_frame.frame_id,
            "syncCalibrationRevision": sync_calibration_revision,
        }
        # 把 reference child 的 videoId/calibrationId 挂到 Parent：即便 Parent 的
        # AnalysisPipelineResult 尚未落盘（或后端重启后丢失），前端仍能确定视频源。
        reference_child = created_children.get(mv.referenceViewId)
        if reference_child is not None:
            parent_updates["videoId"] = reference_child.videoId
            parent_updates["calibrationId"] = reference_child.calibrationId
        parent = self.store.update(parent.id, **parent_updates)
        logger.info("创建双摄 Parent %s（child: %s）", parent.id, [(r.cameraSlot, r.jobId) for r in refs])
        return parent

    # ---- 推进（事件驱动 + 对账共用） ------------------------------------------

    def _children_status(self, parent: AnalysisJobSummary) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for ref in parent.sourceJobs:
            child = self.store.get(ref.jobId)
            statuses[ref.cameraSlot] = child.canonicalStatus if child else "missing"
        return statuses

    def live_view_runs(self, parent: AnalysisJobSummary) -> dict[str, ViewRunSummary]:
        """实时聚合各 child 的 status / stage / progress（运行中也返回最新进度，不落盘）。

        `_advance_parent` 只在 child 终态时刷新 `viewRuns`；运行期间前端轮询 Parent 时
        通过本方法拿到 child 的实时进度，避免一直显示"排队 10%"。
        """
        if parent.executionMode == "joint_tracking_v2":
            # joint 模式没有 dedicated child；进度由 JointExecutor 写入 Parent
            # 内部 ViewRun。不能用空的 sourceJobs 覆盖这份实时快照。
            if parent.viewRuns:
                return dict(parent.viewRuns)
            return {
                str(item.get("cameraSlot")): ViewRunSummary(
                    status="queued",
                    stage="multiview-input-check",
                    progress=0,
                )
                for item in parent.jointViewInputs
                if item.get("cameraSlot")
            }
        runs: dict[str, ViewRunSummary] = {}
        for ref in parent.sourceJobs:
            child = self.store.get(ref.jobId)
            runs[ref.cameraSlot] = ViewRunSummary(
                status=child.canonicalStatus if child else "missing",
                stage=child.stage if child else "queue",
                progress=child.progress if child else 0,
            )
        return runs

    def live_parent_snapshot(
        self,
        parent: AnalysisJobSummary,
        view_runs: dict[str, ViewRunSummary] | None = None,
    ) -> AnalysisJobSummary:
        """把 late-fusion child 实时状态投影到 Parent 顶层阶段（只读）。"""
        runs = view_runs or self.live_view_runs(parent)
        mode = resolve_progress_mode(
            parent.analysisKind,
            parent.executionMode,
            parent.segmentationRequired,
        )
        if parent.segmentationRequired and parent.orchestrationStatus == "waiting_segmentation":
            prerequisite = (
                self.store.get(parent.segmentationPrerequisiteJobId)
                if parent.segmentationPrerequisiteJobId
                else None
            )
            status = prerequisite.canonicalStatus if prerequisite is not None else "missing"
            if status == "running":
                segment_status, segment_progress = "active", prerequisite.progress
            elif status == "succeeded":
                segment_status, segment_progress = "done", 100
            elif status in {"failed", "canceled", "interrupted"}:
                segment_status, segment_progress = "failed", 100
            else:
                segment_status, segment_progress = "pending", 0
            label, detail = stage_details_for(mode, "segment")
            segment_stage = AnalysisStage(
                id="segment",
                label=label,
                status=segment_status,
                detail=(
                    prerequisite.publicErrorMessage or prerequisite.errorMessage
                    if prerequisite is not None and segment_status == "failed"
                    else detail
                ),
                progress=segment_progress,
                errorCode=prerequisite.errorCode if prerequisite is not None and segment_status == "failed" else None,
            )
            stages = merge_stage_progress(parent.stages, segment_stage, mode=mode)
            return parent.model_copy(
                update={
                    "stages": stages,
                    "stage": current_stage_from_stages(stages, fallback="segment"),
                    "progress": compute_progress_from_stages(
                        stages,
                        mode=mode,
                        previous_progress=parent.progress,
                    ),
                    "viewRuns": runs or None,
                }
            )
        if parent.executionMode == "joint_tracking_v2":
            return parent.model_copy(update={"viewRuns": runs or None})

        stages = merge_stage_progress(
            parent.stages,
            AnalysisStage(
                id="multiview-input-check",
                label="素材与同步检查",
                status="done",
                detail="双视频 / 双标定 / 同步信息检查通过",
                progress=100,
            ),
            mode=mode,
        )
        cam1 = runs.get("cam_1")
        cam2 = runs.get("cam_2")
        cam1_status = _view_stage_status(cam1)
        cam2_status = _view_stage_status(cam2)
        # child 实际并行运行，但顶层图按 A → B 顺序展示；A 未开始而 B 已运行
        # 时仍以 A 作为当前聚合节点，完整并行信息由 viewRuns 提供。
        if cam1_status == "pending" and cam2_status == "active":
            cam1_status = "active"
        stages = merge_stage_progress(
            stages,
            _view_stage_event("multiview-view-a", "A 机位视觉分析", cam1_status, cam1),
            mode=mode,
        )
        stages = merge_stage_progress(
            stages,
            _view_stage_event("multiview-view-b", "B 机位视觉分析", cam2_status, cam2),
            mode=mode,
        )
        progress = compute_progress_from_stages(
            stages,
            mode=mode,
            previous_progress=parent.progress,
            view_progress=runs,
        )
        return parent.model_copy(
            update={
                "stages": stages,
                "stage": current_stage_from_stages(stages, fallback="multiview-input-check"),
                "progress": progress,
                "viewRuns": runs,
            }
        )

    def _advance_parent(self, parent: AnalysisJobSummary) -> AnalysisJobSummary | None:
        """根据 child 终态推进 Parent 的 orchestrationStatus（幂等）。"""
        if parent.analysisKind != "multiview" or parent.canonicalStatus != "queued":
            return None
        if parent.executionMode == "joint_tracking_v2":
            # Joint jobs have no Source children; an empty child list is not a
            # failed late-fusion run. The worker claims them via joint_ready.
            return parent
        if parent.orchestrationStatus == "waiting_segmentation":
            return None
        if parent.orchestrationStatus in {"fusing", "composing"}:
            return None  # 已进入执行，不再重推进

        statuses = self._children_status(parent)
        child_status = list(statuses.values())
        view_runs: dict[str, ViewRunSummary] = {}
        for ref in parent.sourceJobs:
            child = self.store.get(ref.jobId)
            if child is None:
                view_runs[ref.cameraSlot] = ViewRunSummary(status="missing", stage="queue", progress=0)
                continue
            view_runs[ref.cameraSlot] = ViewRunSummary(
                status=child.canonicalStatus,
                stage=child.stage,
                progress=child.progress,
            )

        succeeded = [c for c in child_status if c == "succeeded"]
        failed_or_canceled = [c for c in child_status if c in {"failed", "canceled", "interrupted"}]
        pending = [c for c in child_status if c in NON_TERMINAL_STATUSES or c == "missing"]

        if pending:
            new_status = "waiting_sources"
        elif len(succeeded) == len(child_status) and succeeded:
            new_status = "fusion_ready"
        elif succeeded and failed_or_canceled:
            new_status = "fallback_ready"
        else:
            new_status = "interrupted" if "interrupted" in child_status else "failed"

        if new_status in {"failed", "interrupted"}:
            if new_status == "interrupted":
                parent = self.store.mark_interrupted(
                    parent,
                    reason="worker_lost",
                    message="双摄分析失联：至少一路 Worker 没有心跳，已保留最后进度，请重新分析。",
                )
            else:
                parent = self.store.mark_failed(
                    parent,
                    stages=parent.stages,
                    message="双摄分析失败：两路 Source Job 均未完成。",
                )
            parent = self.store.update(parent.id, viewRuns=view_runs)
            return parent

        parent = self.store.update(
            parent.id,
            orchestrationStatus=new_status,
            viewRuns=view_runs,
        )
        logger.info("推进 Parent %s → %s", parent.id, new_status)
        return parent

    def on_job_terminal(self, job: AnalysisJobSummary) -> None:
        """任一 job 进入终态时调用：推进切分前置或 source Parent。"""
        if not job.parentJobId:
            return
        if job.jobRole == "segmentation_prerequisite":
            self.on_segmentation_terminal(job)
            return
        parent = self.store.get(job.parentJobId)
        if parent is None or parent.canonicalStatus in TERMINAL_STATUSES:
            return
        self._advance_parent(parent)

    def on_segmentation_terminal(self, job: AnalysisJobSummary) -> None:
        """Apply the deterministic segmentation result to its Parent once."""
        if job.jobRole != "segmentation_prerequisite" or not job.parentJobId:
            return
        parent = self.store.get(job.parentJobId)
        if parent is None or parent.canonicalStatus in TERMINAL_STATUSES:
            return
        if parent.orchestrationStatus != "waiting_segmentation":
            return
        if parent.segmentationPrerequisiteJobId and parent.segmentationPrerequisiteJobId != job.id:
            return
        mode = resolve_progress_mode(parent.analysisKind, parent.executionMode, True)
        accepted = {"succeeded", "valid_no_rallies"}
        segmentation_status = parent.segmentationStatus or (
            "succeeded" if job.canonicalStatus == "succeeded" else None
        )
        if job.canonicalStatus == "succeeded" and segmentation_status in accepted:
            if not parent.segmentationRunId or not parent.windowPlanHash:
                # A terminal prerequisite without both immutable references is
                # not a publishable formal result.  Do not release joint
                # execution or create late-fusion children on an unbound plan.
                label, detail = stage_details_for(mode, "segment")
                failed_stages = merge_stage_progress(
                    parent.stages,
                    AnalysisStage(
                        id="segment",
                        label=label,
                        status="failed",
                        detail="自动切分结果缺少不可变窗口计划引用。",
                        progress=100,
                        errorCode="ANALYSIS_SEGMENTATION_PUBLISH_FAILED",
                        publicMessage="自动切分结果缺少不可变窗口计划引用，无法继续双摄分析。",
                    ),
                    mode=mode,
                )
                self.store.mark_failed(
                    parent,
                    stages=failed_stages,
                    message="自动切分结果缺少不可变窗口计划引用，无法继续双摄分析。",
                    error_code="ANALYSIS_SEGMENTATION_PUBLISH_FAILED",
                    internal_message=detail,
                )
                return
            label, detail = stage_details_for(mode, "segment")
            stages = merge_stage_progress(
                parent.stages,
                AnalysisStage(
                    id="segment",
                    label=label,
                    status="done",
                    detail=("未检测到有效回合，继续生成空计划" if segmentation_status == "valid_no_rallies" else detail),
                    progress=100,
                ),
                mode=mode,
            )
            updates: dict[str, object] = {
                "stages": stages,
                "stage": "segment",
                "progress": compute_progress_from_stages(stages, mode=mode, previous_progress=parent.progress),
            }
            try:
                if parent.executionMode == "joint_tracking_v2":
                    updates["orchestrationStatus"] = "joint_ready"
                    updates["viewRuns"] = {
                        str(item.get("cameraSlot")): ViewRunSummary(status="queued", stage="queue", progress=10)
                        for item in parent.jointViewInputs
                        if item.get("cameraSlot")
                    }
                    self.store.update(parent.id, **updates)
                else:
                    updated = self.store.update(parent.id, **updates) or parent
                    self._create_late_children_after_segmentation(updated)
            except Exception as exc:  # child creation is part of the prerequisite boundary
                logger.exception("Unable to continue Parent %s after segmentation", parent.id)
                self.store.mark_failed(
                    parent,
                    stages=stages,
                    message="自动切分已完成，但双摄分析子任务创建失败。",
                    error_code="ANALYSIS_SEGMENTATION_PUBLISH_FAILED",
                    internal_message=str(exc),
                )
            return

        # Every non-success terminal result is intentionally surfaced on the
        # public Parent; no visual source child is created in this branch.
        label, detail = stage_details_for(mode, "segment")
        code = job.errorCode or parent.segmentationErrorCode or "ANALYSIS_SEGMENTATION_FAILED"
        message = job.publicErrorMessage or job.errorMessage or "自动回合切分失败，无法继续双摄分析。"
        failed_stages = merge_stage_progress(
            parent.stages,
            AnalysisStage(
                id="segment",
                label=label,
                status="failed" if job.canonicalStatus != "canceled" else "canceled",
                detail=message or detail,
                progress=100,
                errorCode=code,
                publicMessage=message,
            ),
            mode=mode,
        )
        if job.canonicalStatus == "canceled":
            self.store.mark_canceled(parent, message=message)
        elif job.canonicalStatus == "interrupted":
            self.store.mark_interrupted(parent, reason="segmentation_interrupted", message=message)
        else:
            self.store.mark_failed(
                parent,
                stages=failed_stages,
                message=message,
                error_code=code,
                internal_message=job.internalErrorMessage,
            )

    def reconcile_all(self) -> int:
        """启动对账：恢复切分前置和 source child 的依赖推进。"""
        advanced = 0
        for job in self.store.list():
            if job.jobRole == "segmentation_prerequisite" and job.canonicalStatus in TERMINAL_STATUSES:
                parent_before = self.store.get(job.parentJobId) if job.parentJobId else None
                self.on_segmentation_terminal(job)
                parent_after = self.store.get(job.parentJobId) if job.parentJobId else None
                if parent_before is not None and parent_after is not None and parent_before.orchestrationStatus != parent_after.orchestrationStatus:
                    advanced += 1
                continue
            if job.analysisKind != "multiview" or job.canonicalStatus in TERMINAL_STATUSES:
                continue
            if job.orchestrationStatus == "waiting_segmentation":
                prerequisite = self.store.get(job.segmentationPrerequisiteJobId) if job.segmentationPrerequisiteJobId else None
                if prerequisite is not None and prerequisite.canonicalStatus in {"queued", "running"} and self._reuse_waiting_segmentation(job, prerequisite):
                    advanced += 1
                    continue
                if prerequisite is not None and prerequisite.canonicalStatus in TERMINAL_STATUSES:
                    before = job.orchestrationStatus
                    self.on_segmentation_terminal(prerequisite)
                    current = self.store.get(job.id)
                    if current is not None and current.orchestrationStatus != before:
                        advanced += 1
                continue
            before = job.orchestrationStatus
            updated = self._advance_parent(job)
            if updated is not None and updated.orchestrationStatus != before:
                advanced += 1
        if advanced:
            logger.info("启动对账推进了 %s 个双摄 Parent", advanced)
        return advanced

    def _reuse_waiting_segmentation(self, parent: AnalysisJobSummary, prerequisite: AnalysisJobSummary) -> bool:
        """Release a waiting Parent when a compatible full-take plan already exists."""
        take_id = parent.metadata.capture_take_id
        if not take_id:
            return False
        if not prerequisite.inputSignature:
            return False
        try:
            from app.core.config import get_settings
            from app.database import get_session_factory
            from app.services.job_orchestration import _formal_segmentation_provenance

            settings = get_settings()
            provenance = _formal_segmentation_provenance(AnalysisJobCreate(metadata=parent.metadata))
            db = get_session_factory()()
            try:
                run = publish_reusable_segmentation(
                    db,
                    storage=self.storage,
                    capture_take_id=take_id,
                    planning_job_id=parent.id,
                    input_fingerprint=prerequisite.inputSignature,
                    sync_calibration_revision=parent.syncCalibrationRevision,
                    profile=settings.match_state_segmentation_required_profile,
                    package_sha256=str(provenance.get("packageSha256") or "unavailable"),
                    weights_sha256=str(provenance.get("weightsSha256") or "unavailable"),
                    decoder_sha256=str(provenance.get("decoderSha256") or "unavailable"),
                    allow_take_scoped_reuse=True,
                    clip_start_ms=parent.clipStartMs,
                    clip_end_ms=parent.clipEndMs,
                )
            finally:
                db.close()
            if run is None:
                return False
            mode = resolve_progress_mode(parent.analysisKind, parent.executionMode, True)
            label, _ = stage_details_for(mode, "segment")
            stages = merge_stage_progress(
                parent.stages,
                AnalysisStage(id="segment", label=label, status="done", detail="已复用冻结的回合窗口计划", progress=100),
                mode=mode,
            )
            updates: dict[str, object] = {
                "segmentationPrerequisiteJobId": None,
                "segmentationRunId": run.id,
                "windowPlanHash": run.window_plan_hash,
                "segmentationStatus": run.status.value,
                "segmentationArtifactRef": self.storage.logical_artifact_reference(
                    parent.id, self.storage.formal_segmentation_artifact_path(parent.id, take_id)
                ),
                "stages": stages,
                "stage": "segment",
                "progress": compute_progress_from_stages(stages, mode=mode, previous_progress=parent.progress),
                "orchestrationStatus": "joint_ready" if parent.executionMode == "joint_tracking_v2" else "waiting_sources",
            }
            if parent.executionMode == "joint_tracking_v2":
                updates["viewRuns"] = {
                    str(item.get("cameraSlot")): ViewRunSummary(status="queued", stage="queue", progress=10)
                    for item in parent.jointViewInputs if item.get("cameraSlot")
                }
            updated = self.store.update(parent.id, **updates)
            if updated is None:
                return False
            # Advance the Parent before canceling a running prerequisite. Its
            # terminal callback must not turn a successfully rebound Parent
            # into a canceled one.
            _, outcome = self.store.cancel(prerequisite.id)
            if outcome not in {"canceled", "requested", "terminal"}:
                logger.warning("Unable to cancel redundant segmentation %s after rebinding %s", prerequisite.id, parent.id)
            if parent.executionMode != "joint_tracking_v2":
                self._create_late_children_after_segmentation(updated)
            logger.info("复用正式回合切分 %s → 等待中的 Parent %s", run.id, parent.id)
            return True
        except Exception:
            logger.exception("Unable to reuse segmentation for queued Parent %s", parent.id)
            return False

    # ---- 取消 / 删除级联 ------------------------------------------------------

    def cancel_cascade(self, parent: AnalysisJobSummary) -> None:
        """取消 Parent 时级联取消 owned 非终态 children。"""
        child_ids = self.owned_child_ids(parent)
        for child_id in child_ids:
            child = self.store.get(child_id)
            if child is None or child.canonicalStatus in TERMINAL_STATUSES:
                continue
            self.store.cancel(child.id)
        logger.info("取消 Parent %s 及其非终态 children/prerequisite", parent.id)

    def owned_child_ids(self, parent: AnalysisJobSummary) -> list[str]:
        ids = [ref.jobId for ref in parent.sourceJobs]
        if parent.segmentationPrerequisiteJobId and parent.segmentationPrerequisiteJobId not in ids:
            ids.insert(0, parent.segmentationPrerequisiteJobId)
        return ids

    def delete_cascade(self, parent: AnalysisJobSummary) -> list[AnalysisDeleteResult]:
        """删除 Parent 及其 owned child 分析产物 + fusion run 产物；不碰录制资产。"""
        results: list[AnalysisDeleteResult] = []
        for child_id in self.owned_child_ids(parent):
            from app.services import mock_analysis

            results.append(mock_analysis.delete_analysis_job(child_id, allow_internal=True))
        # 删除 fusion run 中间产物目录（best-effort，两处可能的根）
        if parent.fusionRunId:
            run_rel = Path("multiview") / parent.fusionRunId
            for root in (self.storage.outputs_dir,):
                target = root / run_rel
                if target.exists():
                    self.storage.delete_path_tree(target)
            take_root = self.storage.resolve_capture_job_root(parent.id, parent.metadata.capture_take_id)
            if take_root is not None and take_root.parent.exists():
                target = take_root.parent / "multiview" / parent.fusionRunId
                if target.exists():
                    self.storage.delete_path_tree(target)
        return results
