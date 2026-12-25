"""Canonical-tick 双摄球处理器。

该模块只负责把 joint 的同步帧捆绑转换成球侧 evidence/v3。它不拥有视频时间轴，
也不重新打开视频；每个 tick 使用调用方已经确定的 ``SynchronizedFrameBundle``。
球 detector 每个视角每个 tick 只调用一次，tracker 通过 ``update_from_candidates``
消费同一份候选集合。
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
import time
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable, Mapping

import numpy as np

from app.vision.multiview.ball_stereo.artifact_builders import (
    build_stereo_evidence_v1,
    build_v3_trajectory,
)
from app.vision.multiview.ball_stereo.association import associate_views
from app.vision.multiview.ball_stereo.metrics import compute_metrics
from app.vision.multiview.ball_stereo.hybrid_segment_builder import build_hybrid_segment
from app.vision.multiview.ball_stereo.segment_reconstruction import (
    Observation,
    Reconstructed3DSegment,
    reconstruct_segment,
)
from app.vision.multiview.ball_stereo.segment_view_selection import (
    compute_view_segment_metrics,
    select_main_view,
)
from app.vision.multiview.ball_stereo.stereo_measurement import BallStereoMeasurement, measure_stereo
from app.vision.pickleball_game_analysis.ball_quality_gate import QUALITY_GATE_SCHEMA_VERSION
from app.vision.pickleball_game_analysis.ball_contact_event_detector import (
    BallContactEventDetector,
    ContactDetectorConfig,
    HitCandidate,
)
from app.vision.pickleball_game_analysis.ball_event_resolver import BallEventResolver, ResolverConfig
from app.vision.pickleball_game_analysis.ball_flight_segmenter import BallFlightSegmenter
from app.vision.pickleball_game_analysis.ball_shot_assembler import BallShotAssembler
from app.vision.multiview.ball_stereo.contact_turn_detector import DETECTION_METHOD as CONTACT_DETECTION_METHOD
from app.vision.multiview.ball_stereo.contact_turn_detector import ContactTurnDetector
from app.vision.multiview.ball_stereo.ground_bounce_detector import DETECTION_METHOD, GroundBounceDetector
from app.vision.multiview.ball_stereo.volley_detector import DETECTION_METHOD as VOLLEY_DETECTION_METHOD
from app.vision.multiview.ball_stereo.volley_detector import VolleyDetector
from app.vision.pickleball_game_analysis.bounce_detector import BounceDetector, BounceDetectorConfig
from app.vision.pickleball_game_analysis.reconstruction_schemas import (
    ReconstructionConfig,
    TrajectoryEvent,
    event_to_payload,
)
from app.vision.pickleball_game_analysis.schemas import BallFrameSample, BounceEvent, TrajectoryPoint
from app.vision.pickleball_game_analysis.ball_semantic_search_policy import (
    BallBoundaryAction,
    BallSearchPolicy,
    MatchSemanticSnapshot,
    SemanticAuthority,
    SemanticTimelineProvider,
    compute_semantic_shadow_metrics,
)
from app.vision.pickleball_game_analysis.semantic_boundary_calibration import (
    build_semantic_boundary_evaluation_payload,
)


@dataclass
class CanonicalBallAnalysisOutput:
    """球路阶段给 Composer 的稳定内存契约。"""

    v3_trajectory: dict[str, Any]
    stereo_evidence: dict[str, Any]
    diagnostics: dict[str, Any] = field(default_factory=dict)
    status: str = "unavailable"  # succeeded / degraded / unavailable / failed
    detail: str = "双摄球路分析不可用"


def _candidate_tuple(candidate: Any) -> tuple[float, float, float]:
    image_xy = getattr(candidate, "image_xy", None)
    if image_xy is None:
        image_xy = (
            getattr(candidate, "image_x", 0.0),
            getattr(candidate, "image_y", 0.0),
        )
    return (float(image_xy[0]), float(image_xy[1]), float(getattr(candidate, "confidence", 0.0)))


def _canonical_timestamp_ms(frame_sample: Any) -> float:
    """返回经过双摄同步映射的 canonical 时间，兼容历史样本。"""
    mapped = getattr(frame_sample, "mapped_take_timestamp_ms", None)
    if mapped is not None and math.isfinite(float(mapped)):
        return float(mapped)
    return float(frame_sample.source_timestamp_ms)


def _camera_distance_ft(projection: Any, court_xy: tuple[float, float]) -> float:
    """相机到球场上某点的水平距离。"""
    matrix = np.asarray(projection, dtype=float)
    center = -np.linalg.solve(matrix[:, :3], matrix[:, 3])
    return float(np.hypot(center[0] - court_xy[0], center[1] - court_xy[1]))


def _ensure_unique_event_ids(events: list[TrajectoryEvent]) -> list[TrajectoryEvent]:
    """消除不同视角产生的同名事件，避免分段端点解析到另一时刻。"""
    seen: set[str] = set()
    output: list[TrajectoryEvent] = []
    for index, event in enumerate(events):
        base_id = event.event_id or f"{event.event_type.value}-{index + 1}"
        event_id = base_id
        if event_id in seen:
            view_id = str(event.diagnostics.get("view_id") or "merged").replace("@", "-")
            event_id = f"{base_id}@{view_id}"
            suffix = 2
            while event_id in seen:
                event_id = f"{base_id}@{view_id}-{suffix}"
                suffix += 1
            event = replace(event, event_id=event_id)
        seen.add(event_id)
        output.append(event)
    return output


# 新落地判定的时间误差在一帧左右，落地后的抑制窗口可以收窄，反弹后 0.06 秒就击球的情况才不会被误删；
# 落地前 0.08 秒内不可能有真正的击球，窗口保持宽。
CONTACT_IMAGE_MAX_OFFSET_SEC = 0.12
GROUND_BOUNCE_RESOLVER = ResolverConfig(
    bounce_suppress_before_sec=0.08,
    bounce_suppress_after_sec=0.045,
    bounce_suppress_confidence=0.0,
)


class CanonicalBallStereoProcessor:
    """消费 canonical tick，生成不可变 evidence 和 v3 轨迹。"""

    def __init__(
        self,
        *,
        job_id: str,
        take_id: str,
        reference_view_id: str,
        secondary_view_id: str,
        detectors: Mapping[str, Any] | None,
        trackers: Mapping[str, Any] | None,
        projections: Mapping[str, Any] | None,
        runtimes: Mapping[str, Any] | None = None,
        frame_stride: int = 1,
        source_fps: float = 30.0,
        max_time_gate_ms: float = 40.0,
        max_duration_seconds: float | None = None,
        disabled_reason: str | None = None,
        hybrid_enabled: bool = True,
        semantic_provider: SemanticTimelineProvider | None = None,
        semantic_policy: BallSearchPolicy | None = None,
        scene_calibration_revision: int | None = None,
        camera_model_source: str = "homography_constrained_virtual",
        metric_validity: str = "approximate_multiview",
        height_uncertainty_ft: float | None = None,
        scene_quality: dict[str, object] | None = None,
        scene_metric_required: bool = False,
        contact_projections: Mapping[str, Any] | None = None,
    ) -> None:
        self.job_id = job_id
        self.take_id = take_id
        self.reference_view_id = reference_view_id
        self.secondary_view_id = secondary_view_id
        self.detectors = dict(detectors or {})
        self.trackers = dict(trackers or {})
        self.projections = dict(projections or {})
        # 击球判定只要方向准，用没有经过球网微调的四角标定相机；缺省时沿用重建相机。
        self.contact_projections = dict(contact_projections or self.projections)
        self.runtimes = dict(runtimes or {})
        self.frame_stride = max(1, int(frame_stride))
        self.source_fps = max(float(source_fps), 1.0)
        self.effective_fps = self.source_fps / self.frame_stride
        self.max_time_gate_ms = float(max_time_gate_ms)
        self.max_duration_seconds = (
            float(max_duration_seconds)
            if max_duration_seconds is not None and float(max_duration_seconds) > 0
            else None
        )
        self._started_monotonic = time.monotonic()
        self.disabled_reason = disabled_reason
        self.hybrid_enabled = bool(hybrid_enabled)
        self.semantic_provider = semantic_provider
        self.semantic_policy = semantic_policy
        self.scene_calibration_revision = scene_calibration_revision
        self.camera_model_source = camera_model_source
        self.metric_validity = metric_validity
        self.height_uncertainty_ft = height_uncertainty_ft
        self.scene_quality = dict(scene_quality or {})
        self.scene_metric_required = bool(scene_metric_required)
        self.measurements: list[BallStereoMeasurement] = []
        self.observations: list[Observation] = []
        self.pairings: list[dict[str, Any]] = []
        self.pairing_diagnostics: list[dict[str, Any]] = []
        self.candidate_filtering: list[dict[str, Any]] = []
        self.trajectory_points_by_view: dict[str, list[TrajectoryPoint]] = {
            self.reference_view_id: [],
            self.secondary_view_id: [],
        }
        # 刚重新找到球时的几个点还没锁定，不能发布成正式球路，但两个机位互相印证后可以用来找击球。
        self.contact_points_by_view: dict[str, list[TrajectoryPoint]] = {
            self.reference_view_id: [],
            self.secondary_view_id: [],
        }
        self.serve_reset_events: list[TrajectoryEvent] = []
        self.counters: dict[str, int] = {
            "canonical_ticks": 0,
            "available_view_frames": 0,
            "detector_calls": 0,
            "candidate_count": 0,
            "accepted_view_observations": 0,
            "stereo_measurements": 0,
            "unmatched_ticks": 0,
            "rejected_time_gate": 0,
            "timed_out": 0,
        }
        self._failure_reason: str | None = disabled_reason
        self._disabled = disabled_reason is not None
        self._last_trusted_xyz: tuple[float, float, float] | None = None
        self._prepared_ticks: dict[int, dict[str, Any]] = {}
        self._semantic_evidence_by_tick: dict[int, dict[str, Any]] = {}
        self._committed_tick_ids: set[int] = set()
        self.semantic_snapshots: list[MatchSemanticSnapshot] = []
        self.semantic_decisions: list[Any] = []
        self.semantic_boundary_events: list[dict[str, Any]] = []
        self._semantic_hard_gate_active = False
        self._semantic_boundary_action_ids: set[str] = set()

    @classmethod
    def unavailable(cls, *, job_id: str, take_id: str, reason: str) -> "CanonicalBallStereoProcessor":
        return cls(
            job_id=job_id,
            take_id=take_id,
            reference_view_id="cam_1",
            secondary_view_id="cam_2",
            detectors={},
            trackers={},
            projections={},
            disabled_reason=reason,
        )

    def prepare_tick(self, *, tick_id: int, bundle: Any) -> None:
        """只执行 detector/filter 并缓存候选，不推进任何 BallTracker 状态。"""
        if self._disabled:
            return
        if tick_id in self._committed_tick_ids or tick_id in self._prepared_ticks:
            self.counters["duplicate_prepare_calls"] = self.counters.get("duplicate_prepare_calls", 0) + 1
            return
        if (
            self.max_duration_seconds is not None
            and time.monotonic() - self._started_monotonic > self.max_duration_seconds
        ):
            self.counters["timed_out"] += 1
            self._disable("双摄球路分析阶段超时，已保留球员分析结果")
            return

        prepared_views: dict[str, dict[str, Any]] = {}
        for view_id in (self.reference_view_id, self.secondary_view_id):
            if bundle.frame_status.get(view_id) != "available":
                continue
            frame_sample = bundle.views.get(view_id)
            if frame_sample is None:
                self.counters["missing_bundle_frames"] = self.counters.get("missing_bundle_frames", 0) + 1
                continue
            frame = getattr(frame_sample, "frame", None)
            if frame is None:
                runtime = self.runtimes.get(view_id)
                frame = runtime.get_frame(frame_sample.source_frame_index) if runtime is not None else None
            if frame is None:
                self.counters["decode_missing_frames"] = self.counters.get("decode_missing_frames", 0) + 1
                continue
            detector = self.detectors.get(view_id)
            tracker = self.trackers.get(view_id)
            if detector is None or tracker is None:
                self._disable("球 detector/tracker 未配置")
                return
            try:
                raw_candidates = list(
                    detector.detect(frame, conf=float(getattr(tracker.config, "confidence", 0.18)))
                )
                self.counters["detector_calls"] += 1
                self.counters["candidate_count"] += len(raw_candidates)
                if hasattr(tracker, "filter_candidates"):
                    filter_result = tracker.filter_candidates(raw_candidates, frame.shape)
                    shared_candidates = list(filter_result.candidates)
                    decisions = [
                        {
                            "candidate_id": decision.candidate_id,
                            "image_xy": list(decision.image_xy),
                            "accepted": decision.accepted,
                            "reason": decision.reason,
                            "diagnostics": dict(decision.diagnostics),
                        }
                        for decision in filter_result.decisions
                    ]
                else:
                    shared_candidates = raw_candidates
                    decisions = []
                self.candidate_filtering.append(
                    {"tick_id": tick_id, "view_id": view_id, "decisions": decisions, "phase": "prepare"}
                )
                snapshots = (
                    tracker.pre_tick_snapshot(_canonical_timestamp_ms(frame_sample) / 1000.0)
                    if hasattr(tracker, "pre_tick_snapshot")
                    else None
                )
                prepared_views[view_id] = {
                    "frame": frame,
                    "frame_sample": frame_sample,
                    "raw_candidates": raw_candidates,
                    "shared_candidates": shared_candidates,
                    "snapshot": snapshots,
                }
            except Exception as exc:  # noqa: BLE001
                self._disable(f"球检测运行失败：{exc}")
                return
        self._prepared_ticks[tick_id] = {"bundle": bundle, "views": prepared_views}

    def commit_tick(
        self,
        *,
        tick_id: int,
        bundle: Any,
        semantic_evidence: Mapping[str, Any] | None = None,
    ) -> None:
        """在当 tick 球员上下文完成后提交一次 tracker 更新。"""
        if tick_id in self._committed_tick_ids:
            self.counters["duplicate_commit_calls"] = self.counters.get("duplicate_commit_calls", 0) + 1
            return
        self._semantic_evidence_by_tick[tick_id] = dict(semantic_evidence or {})
        self.process_tick(tick_id=tick_id, bundle=bundle)

    def process_tick(self, *, tick_id: int, bundle: Any) -> None:
        """处理一个 canonical tick；任何球侧异常都降级，不打断球员主链。"""
        if tick_id in self._committed_tick_ids:
            self.counters["duplicate_process_calls"] = self.counters.get("duplicate_process_calls", 0) + 1
            return
        self._committed_tick_ids.add(tick_id)
        self.counters["canonical_ticks"] += 1
        if self._disabled:
            return
        if (
            self.max_duration_seconds is not None
            and time.monotonic() - self._started_monotonic > self.max_duration_seconds
        ):
            self.counters["timed_out"] += 1
            self._disable("双摄球路分析阶段超时，已保留球员分析结果")
            return

        prepared_tick = self._prepared_ticks.pop(tick_id, None)
        semantic_evidence = self._semantic_evidence_by_tick.pop(tick_id, {})
        semantic_snapshot = None
        semantic_decision = None
        if self.semantic_provider is not None and self.semantic_policy is not None:
            raw_count = sum(
                len(view.get("raw_candidates", ()))
                for view in (prepared_tick or {}).get("views", {}).values()
            )
            semantic_snapshot = self.semantic_provider.snapshot(
                float(bundle.take_timestamp_ms),
                evidence={
                    **semantic_evidence,
                    "raw_candidate_count": raw_count,
                    "ball_continuity": max(
                        (
                            float(getattr(view.get("snapshot"), "continuity_score", 0.0))
                            for view in (prepared_tick or {}).get("views", {}).values()
                        ),
                        default=0.0,
                    ),
                },
            )
            semantic_decision = self.semantic_policy.evaluate(
                semantic_snapshot,
                raw_candidate_count=raw_count,
            )
            self.semantic_snapshots.append(semantic_snapshot)
            self.semantic_decisions.append(semantic_decision)
            self.counters["semantic_tick_count"] = self.counters.get("semantic_tick_count", 0) + 1
            if semantic_snapshot.semantic_fallback:
                self.counters["semantic_fallback_tick_count"] = self.counters.get("semantic_fallback_tick_count", 0) + 1
            if not semantic_decision.formal_publish_allowed:
                self.counters["semantic_formal_suppression_tick_count"] = (
                    self.counters.get("semantic_formal_suppression_tick_count", 0) + 1
                )

        semantic_enforced_authority = bool(
            semantic_decision is not None
            and semantic_decision.policy_mode.value == "enforced"
            and semantic_decision.rollout_enabled
            and semantic_decision.authority in {SemanticAuthority.MANUAL, SemanticAuthority.CORRECTED}
        )
        semantic_boundary_should_apply = bool(
            semantic_enforced_authority
            and semantic_decision is not None
            and semantic_decision.boundary_action != BallBoundaryAction.NONE
        )
        if semantic_boundary_should_apply and semantic_decision is not None:
            action_id = semantic_decision.boundary_action_id
            self.semantic_boundary_events.append(
                {
                    "tick_id": tick_id,
                    "take_timestamp_ms": float(bundle.take_timestamp_ms),
                    "action": semantic_decision.boundary_action.value,
                    "action_id": action_id,
                    "phase": semantic_decision.phase.value,
                    "authority": semantic_decision.authority.value,
                    "applied_views": [],
                    "duplicate": bool(action_id and action_id in self._semantic_boundary_action_ids),
                }
            )
            if action_id:
                self._semantic_boundary_action_ids.add(action_id)

        candidates_by_view: dict[str, list[tuple[float, float, float]]] = {}
        samples_by_view: dict[str, Any] = {}
        snapshots_by_view: dict[str, Any] = {}
        for view_id in (self.reference_view_id, self.secondary_view_id):
            prepared_view = (prepared_tick or {}).get("views", {}).get(view_id)
            if bundle.frame_status.get(view_id) != "available":
                continue
            frame_sample = prepared_view.get("frame_sample") if prepared_view else bundle.views.get(view_id)
            if frame_sample is None:
                self.counters["missing_bundle_frames"] = self.counters.get("missing_bundle_frames", 0) + 1
                continue
            frame = prepared_view.get("frame") if prepared_view else getattr(frame_sample, "frame", None)
            if frame is None:
                runtime = self.runtimes.get(view_id)
                frame = runtime.get_frame(frame_sample.source_frame_index) if runtime is not None else None
            if frame is None:
                self.counters["decode_missing_frames"] = self.counters.get("decode_missing_frames", 0) + 1
                continue
            detector = self.detectors.get(view_id)
            tracker = self.trackers.get(view_id)
            if detector is None or tracker is None:
                self._disable("球 detector/tracker 未配置")
                return
            try:
                if prepared_view is not None:
                    raw_candidates = list(prepared_view["raw_candidates"])
                    shared_candidates = list(prepared_view["shared_candidates"])
                    snapshots_by_view[view_id] = prepared_view.get("snapshot")
                else:
                    raw_candidates = list(
                        detector.detect(frame, conf=float(getattr(tracker.config, "confidence", 0.18)))
                    )
                    self.counters["detector_calls"] += 1
                    self.counters["candidate_count"] += len(raw_candidates)
                    if hasattr(tracker, "filter_candidates"):
                        filter_result = tracker.filter_candidates(raw_candidates, frame.shape)
                        shared_candidates = list(filter_result.candidates)
                        decisions = [
                            {
                                "candidate_id": decision.candidate_id,
                                "image_xy": list(decision.image_xy),
                                "accepted": decision.accepted,
                                "reason": decision.reason,
                                "diagnostics": dict(decision.diagnostics),
                            }
                            for decision in filter_result.decisions
                        ]
                    else:
                        shared_candidates = raw_candidates
                        decisions = []
                    self.candidate_filtering.append(
                        {"tick_id": tick_id, "view_id": view_id, "decisions": decisions, "phase": "commit"}
                    )
                    snapshots_by_view[view_id] = (
                        tracker.pre_tick_snapshot(_canonical_timestamp_ms(frame_sample) / 1000.0)
                        if hasattr(tracker, "pre_tick_snapshot")
                        else None
                    )

                boundary_result: dict[str, Any] = {}
                if semantic_boundary_should_apply and semantic_decision is not None:
                    action_id = semantic_decision.boundary_action_id
                    if hasattr(tracker, "apply_semantic_boundary"):
                        boundary_result = tracker.apply_semantic_boundary(
                            semantic_decision.boundary_action.value,
                            action_id,
                            timestamp_sec=_canonical_timestamp_ms(frame_sample) / 1000.0,
                        )
                    if self.semantic_boundary_events:
                        self.semantic_boundary_events[-1].setdefault("view_results", {})[view_id] = boundary_result
                        if boundary_result.get("applied"):
                            self.semantic_boundary_events[-1]["applied_views"].append(view_id)

                hard_gate = bool(
                    semantic_decision is not None
                    and semantic_decision.hard_gate_active
                    and not semantic_decision.tracker_update_allowed
                )
                if hard_gate:
                    self._semantic_hard_gate_active = True
                    sample = BallFrameSample(
                        frame_index=int(frame_sample.source_frame_index),
                        timestamp_sec=_canonical_timestamp_ms(frame_sample) / 1000.0,
                        image_xy=None,
                        court_xy=None,
                        confidence=None,
                        visible=bool(raw_candidates),
                        accepted=False,
                        candidate_count=len(raw_candidates),
                        reject_reason=semantic_decision.reason,
                        source="semantic_policy",
                        track_state=tracker.track_state.value,
                        overall_decision=semantic_decision.action.value,
                        publication_eligible=False,
                        quality_status="diagnostic_only",
                        diagnostics={
                            "semantic_snapshot": semantic_snapshot.to_dict() if semantic_snapshot else None,
                            "semantic_decision": semantic_decision.to_dict(),
                            "boundary_result": boundary_result,
                            "formal_candidate_count_before": len(raw_candidates),
                            "formal_candidate_count_after": 0,
                        },
                    )
                else:
                    if self._semantic_hard_gate_active and not boundary_result.get("applied"):
                        if hasattr(tracker, "clear"):
                            tracker.clear()
                    self._semantic_hard_gate_active = False
                    sample = tracker.update_from_candidates(
                        frame_index=int(frame_sample.source_frame_index),
                        timestamp_sec=_canonical_timestamp_ms(frame_sample) / 1000.0,
                        view_candidates=shared_candidates,
                        frame_shape=frame.shape,
                        homography=None,
                    )
                    if semantic_decision is not None:
                        if not semantic_decision.formal_publish_allowed:
                            sample = replace(
                                sample,
                                source="semantic_warm",
                                publication_eligible=False,
                                quality_status="warm_diagnostic",
                                overall_decision=semantic_decision.action.value,
                            )
                        sample = replace(
                            sample,
                            diagnostics={
                                **dict(sample.diagnostics),
                                "semantic_snapshot": semantic_snapshot.to_dict() if semantic_snapshot else None,
                                "semantic_decision": semantic_decision.to_dict(),
                                "boundary_result": boundary_result,
                                "formal_candidate_count_before": len(raw_candidates),
                                "formal_candidate_count_after": (
                                    1 if semantic_decision.formal_publish_allowed and sample.accepted else 0
                                ),
                            },
                        )
            except Exception as exc:  # noqa: BLE001 - 球侧不可用不得破坏球员主链
                self._disable(f"球检测运行失败：{exc}")
                return
            self.counters["available_view_frames"] += 1
            candidates_by_view[view_id] = (
                []
                if semantic_decision is not None and not semantic_decision.formal_publish_allowed
                else [_candidate_tuple(item) for item in shared_candidates]
            )
            samples_by_view[view_id] = sample
            if getattr(sample, "accepted", False) and getattr(sample, "image_xy", None) is not None:
                self.counters["accepted_view_observations"] += 1

        self._append_canonical_trajectory_points(tick_id, bundle, samples_by_view)

        if (
            self.reference_view_id not in candidates_by_view
            or self.secondary_view_id not in candidates_by_view
            or self.reference_view_id not in self.projections
            or self.secondary_view_id not in self.projections
        ):
            self._append_single_view_observations(bundle, samples_by_view)
            self.counters["unmatched_ticks"] += 1
            return

        ref_sample = bundle.views[self.reference_view_id]
        sec_sample = bundle.views[self.secondary_view_id]
        # source_timestamp_ms 是各摄像机自己的媒体时钟；跨视角配对必须使用
        # 同步标定映射后的 canonical 时间，否则一个已知的固定 offset 会被误判为
        # “不同步”（例如 60 FPS 下 36 ms offset > 16.7 ms gate）。
        ref_ts = _canonical_timestamp_ms(ref_sample)
        sec_ts = _canonical_timestamp_ms(sec_sample)
        if abs(ref_ts - sec_ts) > self.max_time_gate_ms:
            self._append_single_view_observations(bundle, samples_by_view)
            self.counters["rejected_time_gate"] += 1
            return
        pairs = associate_views(
            cam1_candidates=candidates_by_view[self.reference_view_id],
            cam2_candidates=candidates_by_view[self.secondary_view_id],
            projection_cam1=self.projections[self.reference_view_id],
            projection_cam2=self.projections[self.secondary_view_id],
            cam1_timestamp_ms=ref_ts,
            cam2_timestamp_ms=sec_ts,
            max_time_gate_ms=self.max_time_gate_ms,
            cam1_continuity=float(getattr(snapshots_by_view.get(self.reference_view_id), "continuity_score", 0.0)),
            cam2_continuity=float(getattr(snapshots_by_view.get(self.secondary_view_id), "continuity_score", 0.0)),
            cam1_scale_consistency=(
                1.0 if getattr(snapshots_by_view.get(self.reference_view_id), "recent_area_ratio", None) is not None else 0.5
            ),
            cam2_scale_consistency=(
                1.0 if getattr(snapshots_by_view.get(self.secondary_view_id), "recent_area_ratio", None) is not None else 0.5
            ),
            cam1_direction_consistency=(
                1.0 if getattr(snapshots_by_view.get(self.reference_view_id), "recent_velocity_px_per_sec", None) is not None else 0.5
            ),
            cam2_direction_consistency=(
                1.0 if getattr(snapshots_by_view.get(self.secondary_view_id), "recent_velocity_px_per_sec", None) is not None else 0.5
            ),
            previous_xyz=self._last_trusted_xyz,
        )
        if not pairs:
            self._append_single_view_observations(bundle, samples_by_view)
            self.counters["unmatched_ticks"] += 1
            return
        trusted_pairs = [candidate_pair for candidate_pair in pairs if candidate_pair.anchor_eligible]
        if not trusted_pairs:
            self.pairing_diagnostics.extend(
                {
                    "tick_id": tick_id,
                    "cam1_source_frame_index": int(ref_sample.source_frame_index),
                    "cam2_source_frame_index": int(sec_sample.source_frame_index),
                    "cam1_timestamp_ms": ref_ts,
                    "cam2_timestamp_ms": sec_ts,
                    "take_timestamp_ms": float(bundle.take_timestamp_ms),
                    "sync_error_ms": abs(ref_ts - sec_ts),
                    "association_score": candidate_pair.score,
                    "quality_label": candidate_pair.quality_label,
                    "anchor_eligible": False,
                    "measurement_published": False,
                    "rejection_reason": candidate_pair.rejection_reason,
                    "quality_components": dict(candidate_pair.quality_components),
                    "time_gate_ms": self.max_time_gate_ms,
                }
                for candidate_pair in pairs
            )
            self.counters["low_quality_pair_diagnostics"] = self.counters.get("low_quality_pair_diagnostics", 0) + len(pairs)
            self._append_single_view_observations(bundle, samples_by_view)
            self.counters["unmatched_ticks"] += 1
            return
        pair = trusted_pairs[0]
        try:
            measurement = pair.stereo_measurement or measure_stereo(
                projection_cam1=self.projections[self.reference_view_id],
                projection_cam2=self.projections[self.secondary_view_id],
                image_xy1=pair.cam1_candidate[:2],
                image_xy2=pair.cam2_candidate[:2],
                cam1_timestamp_ms=ref_ts,
                cam2_timestamp_ms=sec_ts,
                take_timestamp_ms=float(bundle.take_timestamp_ms),
                sync_error_ms=abs(ref_ts - sec_ts),
                max_time_delta_ms=self.max_time_gate_ms,
            )
        except (ValueError, FloatingPointError, np.linalg.LinAlgError):
            self.counters["triangulation_rejected"] = self.counters.get("triangulation_rejected", 0) + 1
            return
        if not measurement.depth_valid:
            self.counters["depth_rejected"] = self.counters.get("depth_rejected", 0) + 1
            return
        measurement = measurement.__class__(
                **{
                    **measurement.__dict__,
                "canonical_tick": tick_id,
                "cam1_source_frame_index": int(ref_sample.source_frame_index),
                "cam2_source_frame_index": int(sec_sample.source_frame_index),
                    "high_quality_anchor": (
                        pair.anchor_eligible
                        and (
                            not self.scene_metric_required
                            or self.metric_validity == "metric_multiview"
                        )
                    ),
                    "quality_components": {
                        **dict(pair.quality_components),
                        "scene_metric_anchor_eligible": float(
                            not self.scene_metric_required
                            or self.metric_validity == "metric_multiview"
                        ),
                    },
                    "scene_calibration_revision": self.scene_calibration_revision,
                    "camera_model_source": self.camera_model_source,
                    "metric_validity": self.metric_validity,
                    "height_uncertainty_ft": self.height_uncertainty_ft,
                    "scene_quality": dict(self.scene_quality),
                }
        )
        self.measurements.append(measurement)
        if pair.anchor_eligible and (
            not self.scene_metric_required or self.metric_validity == "metric_multiview"
        ):
            self._last_trusted_xyz = (
                measurement.estimated_x_ft,
                measurement.estimated_y_ft,
                measurement.estimated_z_ft,
            )
        self.observations.extend(
            [
                Observation(
                    ref_ts / 1000.0,
                    0,
                    float(pair.cam1_candidate[0]),
                    float(pair.cam1_candidate[1]),
                    self.projections[self.reference_view_id],
                    paired=pair.anchor_eligible,
                    source_view_id=self.reference_view_id,
                    quality_components=dict(pair.quality_components),
                ),
                Observation(
                    sec_ts / 1000.0,
                    1,
                    float(pair.cam2_candidate[0]),
                    float(pair.cam2_candidate[1]),
                    self.projections[self.secondary_view_id],
                    paired=pair.anchor_eligible,
                    source_view_id=self.secondary_view_id,
                    quality_components=dict(pair.quality_components),
                ),
            ]
        )
        self.counters["stereo_measurements"] += 1
        self.pairings.append(
            {
                "tick_id": tick_id,
                "cam1_source_frame_index": int(ref_sample.source_frame_index),
                "cam2_source_frame_index": int(sec_sample.source_frame_index),
                "cam1_timestamp_ms": ref_ts,
                "cam2_timestamp_ms": sec_ts,
                "cam1_source_timestamp_ms": float(ref_sample.source_timestamp_ms),
                "cam2_source_timestamp_ms": float(sec_sample.source_timestamp_ms),
                "take_timestamp_ms": float(bundle.take_timestamp_ms),
                "sync_error_ms": abs(ref_ts - sec_ts),
                "association_score": pair.score,
                "quality_label": pair.quality_label,
                "anchor_eligible": pair.anchor_eligible,
                "quality_components": dict(pair.quality_components),
                "time_gate_ms": self.max_time_gate_ms,
            }
        )

    def _append_canonical_trajectory_points(
        self,
        tick_id: int,
        bundle: Any,
        samples_by_view: Mapping[str, Any],
    ) -> None:
        """每个 canonical tick 为两路各保存一个点（含显式缺失）。"""
        timestamp_sec = float(bundle.take_timestamp_ms) / 1000.0
        for view_id in (self.reference_view_id, self.secondary_view_id):
            sample = samples_by_view.get(view_id)
            tracked_xy = getattr(sample, "image_xy", None) if getattr(sample, "accepted", False) else None
            self.contact_points_by_view[view_id].append(
                TrajectoryPoint(
                    frame_index=int(tick_id),
                    timestamp_sec=timestamp_sec,
                    image_xy=(float(tracked_xy[0]), float(tracked_xy[1])) if tracked_xy is not None else None,
                    court_xy=None,
                    confidence=getattr(sample, "confidence", None) if tracked_xy is not None else None,
                    source=getattr(sample, "source", "missing") if sample is not None else "missing",
                )
            )
            accepted = bool(
                sample is not None
                and getattr(sample, "accepted", False)
                and getattr(sample, "publication_eligible", True)
            )
            image_xy = getattr(sample, "image_xy", None) if accepted else None
            self.trajectory_points_by_view[view_id].append(
                TrajectoryPoint(
                    frame_index=int(tick_id),
                    timestamp_sec=timestamp_sec,
                    image_xy=(float(image_xy[0]), float(image_xy[1])) if image_xy is not None else None,
                    court_xy=getattr(sample, "court_xy", None) if accepted else None,
                    confidence=getattr(sample, "confidence", None) if accepted else None,
                    source=getattr(sample, "source", "missing") if sample is not None else "missing",
                    diagnostics={
                        "view_id": view_id,
                        "source_frame_index": (
                            int(bundle.views[view_id].source_frame_index)
                            if bundle.views.get(view_id) is not None
                            else None
                        ),
                        "ball_frame_diagnostics": dict(getattr(sample, "diagnostics", {}) or {}),
                    },
                )
            )

    def add_serve_reset_event(self, event: TrajectoryEvent) -> None:
        """允许调用方把已验证的 serve reset 注入 canonical 切段时间轴。"""
        self.serve_reset_events.append(event)

    def _resolve_events(self) -> tuple[list[TrajectoryEvent], dict[str, Any]]:
        """按视角检测事件，再在 canonical 时间上确定性去重。"""
        all_events: list[TrajectoryEvent] = []
        diagnostics: dict[str, Any] = {"views": {}}
        bounces_by_view = self._detect_ground_bounces()
        contacts_by_view = self._detect_contacts(bounces_by_view)
        diagnostics["bounce_method"] = DETECTION_METHOD if bounces_by_view is not None else "trajectory_lag20"
        diagnostics["hit_method"] = (
            CONTACT_DETECTION_METHOD if contacts_by_view is not None else "single_view_velocity_change"
        )
        for view_id, points in self.trajectory_points_by_view.items():
            if contacts_by_view is None:
                contact_detector = BallContactEventDetector(
                    ContactDetectorConfig(
                        effective_fps=self.effective_fps,
                        frame_stride=1,
                        max_context_gap_sec=max(0.12, 1.75 / self.effective_fps),
                    )
                )
                hit_candidates = contact_detector.detect(points, fps=self.effective_fps, frame_stride=1)
            else:
                hit_candidates = contacts_by_view[view_id]
            if bounces_by_view is None:
                bounce_events = BounceDetector(BounceDetectorConfig(fps=self.effective_fps)).detect(points)
                known_bounces = bounce_events
            else:
                bounce_events = bounces_by_view.get(view_id, [])
                # 落地是同一个物理事件：任一机位确认后，两个机位的击球候选都要避开它。
                known_bounces = [bounce for bounces in bounces_by_view.values() for bounce in bounces]
            resolver = BallEventResolver(GROUND_BOUNCE_RESOLVER if bounces_by_view is not None else None)
            # 落地不会让球掉头，所以两机位确认的击球不受附近落地抑制（例如半截击）。
            candidates = resolver.prefilter(
                hit_candidates, known_bounces if contacts_by_view is None else [], fps=self.effective_fps
            )
            attributions = {}
            # Roster ownership is resolved after deduplication and final F1 publication.
            events = resolver.finalize(candidates, bounce_events, attributions=attributions)
            for event_index, event in enumerate(events):
                event.diagnostics["view_id"] = view_id
                # A bounce is a ground event: its image point can use the
                # calibrated ground homography even when 3-D height is unavailable.
                # Airborne hits must never receive this ground projection.
                if event.event_type.value != "bounce" or event.court_xy is not None or event.image_xy is None:
                    continue
                court_xy = self._ground_court_xy(view_id, event.image_xy)
                if court_xy is not None:
                    events[event_index] = replace(
                        event, court_xy=court_xy,
                        diagnostics={**event.diagnostics, "court_coordinate_source": "calibrated_ground_homography"},
                    )
            all_events.extend(events)
            diagnostics["views"][view_id] = {
                "hit_candidates": len(hit_candidates),
                "confirmed_hits": sum(candidate.status == "confirmed_hit" for candidate in hit_candidates),
                "bounce_events": len(bounce_events),
                "resolved_events": len(events),
            }
        all_events.extend(self.serve_reset_events)
        merged: list[TrajectoryEvent] = []
        for event in sorted(all_events, key=lambda item: (item.timestamp_sec, item.event_type.value, -item.confidence)):
            duplicate_index = next(
                (
                    index
                    for index, kept in enumerate(merged)
                    if kept.event_type == event.event_type
                    and abs(kept.timestamp_sec - event.timestamp_sec) <= 0.08
                ),
                None,
            )
            if duplicate_index is None:
                merged.append(event)
            elif event.confidence > merged[duplicate_index].confidence:
                merged[duplicate_index] = event
        merged.sort(key=lambda item: (item.frame_index, item.timestamp_sec, item.event_type.value))
        merged = _ensure_unique_event_ids(merged)
        diagnostics["merged_event_count"] = len(merged)
        return merged, diagnostics

    def _ground_court_xy(self, view_id: str, image_xy: tuple[float, float]) -> tuple[float, float] | None:
        """把地面上的图像点换成 canonical 球场坐标；只能用于落地点。"""
        runtime = self.runtimes.get(view_id)
        homography = getattr(runtime, "homography", None)
        if homography is None:
            return None
        point = np.asarray(homography, dtype=float) @ np.array([*image_xy, 1.0])
        if not np.isfinite(point).all() or abs(point[2]) <= 1e-9:
            return None
        x, y = (point[:2] / point[2]).tolist()
        if getattr(getattr(runtime, "view_input", None), "court_orientation", None) == "rotate_180":
            x, y = 20.0 - x, 44.0 - y
        return (x, y)

    def _detect_ground_bounces(self) -> dict[str, list[BounceEvent]] | None:
        """用两个机位一起找落地，按球更大的机位归类；缺可用标定时返回 None，沿用旧规则。"""
        homographies = {
            view_id: getattr(self.runtimes.get(view_id), "homography", None)
            for view_id in self.trajectory_points_by_view
        }
        if any(homography is None for homography in homographies.values()):
            return None
        try:
            bounces = GroundBounceDetector().detect(self.trajectory_points_by_view, homographies)
        except (ValueError, np.linalg.LinAlgError):
            return None

        by_view: dict[str, list[BounceEvent]] = {view_id: [] for view_id in self.trajectory_points_by_view}
        for index, bounce in enumerate(bounces):
            court_points = [
                court_xy
                for view_id, image_xy in bounce.image_xy_by_view.items()
                if (court_xy := self._ground_court_xy(view_id, image_xy)) is not None
            ]
            # 球心离地有半个球高，两个机位的误差方向相反，取平均可以抵消。
            court_xy = tuple(np.mean(court_points, axis=0).tolist()) if court_points else None
            nearest = min(
                self.trajectory_points_by_view[bounce.view_id],
                key=lambda point: abs(point.timestamp_sec - bounce.timestamp_sec),
            )
            by_view[bounce.view_id].append(
                BounceEvent(
                    event_id=f"bounce-{index + 1}",
                    frame_index=nearest.frame_index,
                    timestamp_sec=nearest.timestamp_sec,
                    image_xy=bounce.image_xy_by_view[bounce.view_id],
                    court_xy=court_xy,
                    confidence=bounce.confidence,
                    detection_method=DETECTION_METHOD,
                    diagnostics={
                        **bounce.diagnostics,
                        "refined_timestamp_sec": round(bounce.timestamp_sec, 6),
                        "court_coordinate_source": (
                            "dual_view_ground_average" if len(court_points) > 1 else "calibrated_ground_homography"
                        ),
                    },
                )
            )
        return by_view

    def _detect_contacts(
        self, bounces_by_view: Mapping[str, list[BounceEvent]] | None = None
    ) -> dict[str, list[HitCandidate]] | None:
        """用两个机位一起找击球，每次击球归到看得更清楚的机位；相机不可用时返回 None，沿用旧规则。"""
        if any(view_id not in self.contact_projections for view_id in self.contact_points_by_view):
            return None
        try:
            detector = ContactTurnDetector()
            track = detector.track(self.contact_points_by_view, self.contact_projections)
        except (ValueError, np.linalg.LinAlgError):
            return None
        if track is None:
            return None
        contacts = detector.contacts(track)
        # 没有双机位落地结果时，截击无从判断。
        volleys = (
            VolleyDetector().classify(
                track,
                contacts,
                [
                    bounce.diagnostics["refined_timestamp_sec"]
                    for bounces in bounces_by_view.values()
                    for bounce in bounces
                ],
                self.contact_projections,
            )
            if bounces_by_view is not None
            else [None] * len(contacts)
        )

        seen = {
            view_id: [point for point in points if point.image_xy is not None]
            for view_id, points in self.contact_points_by_view.items()
        }
        ticks = self.contact_points_by_view[self.reference_view_id]
        by_view: dict[str, list[HitCandidate]] = {view_id: [] for view_id in self.contact_points_by_view}
        for contact, volley in zip(contacts, volleys, strict=True):
            nearest = {
                view_id: min(points, key=lambda point: abs(point.timestamp_sec - contact.timestamp_sec))
                for view_id, points in seen.items()
            }
            view_id = min(
                nearest,
                key=lambda view: (
                    # 相差一帧以内算同样及时，再选离击球点近的相机，那里球和人都更大。
                    round(abs(nearest[view].timestamp_sec - contact.timestamp_sec) * self.effective_fps / 2),
                    _camera_distance_ft(self.contact_projections[view], contact.court_xy),
                ),
            )
            tick = min(ticks, key=lambda point: abs(point.timestamp_sec - contact.timestamp_sec))
            by_view[view_id].append(
                HitCandidate(
                    frame_index=tick.frame_index,
                    timestamp_sec=tick.timestamp_sec,
                    image_xy=nearest[view_id].image_xy,
                    confidence=contact.confidence,
                    status="confirmed_hit",
                    diagnostics={
                        "detection_method": CONTACT_DETECTION_METHOD,
                        "contact_kind": contact.kind,
                        "refined_timestamp_sec": round(contact.timestamp_sec, 6),
                        "speed_in_ft_s": round(contact.speed_in, 3),
                        "speed_out_ft_s": round(contact.speed_out, 3),
                        "unseen_sec": round(contact.unseen_sec, 3),
                        "image_offset_sec": round(nearest[view_id].timestamp_sec - contact.timestamp_sec, 3),
                        # 归属球员时用：击球点附近每个机位最近的球点，太远的不算。
                        "image_xy_by_view": {
                            view: point.image_xy
                            for view, point in nearest.items()
                            if abs(point.timestamp_sec - contact.timestamp_sec) <= CONTACT_IMAGE_MAX_OFFSET_SEC
                        },
                        **({"volley": {"method": VOLLEY_DETECTION_METHOD, **asdict(volley)}} if volley else {}),
                    },
                )
            )
        return by_view

    def _canonical_points(self) -> list[TrajectoryPoint]:
        """切段时间轴优先使用参考视角，缺失 tick 才借用副视角。"""
        reference = self.trajectory_points_by_view[self.reference_view_id]
        secondary = self.trajectory_points_by_view[self.secondary_view_id]
        points: list[TrajectoryPoint] = []
        for index in range(max(len(reference), len(secondary))):
            ref = reference[index] if index < len(reference) else None
            sec = secondary[index] if index < len(secondary) else None
            chosen = ref if ref is not None and ref.image_xy is not None else sec or ref
            if chosen is not None:
                points.append(chosen)
        return points

    def _append_single_view_observations(self, bundle: Any, samples_by_view: Mapping[str, Any]) -> None:
        for view_id, sample in samples_by_view.items():
            if (
                not getattr(sample, "accepted", False)
                or not getattr(sample, "publication_eligible", True)
                or getattr(sample, "image_xy", None) is None
            ):
                continue
            projection = self.projections.get(view_id)
            frame_sample = bundle.views.get(view_id)
            if projection is None or frame_sample is None:
                continue
            self.observations.append(
                Observation(
                    _canonical_timestamp_ms(frame_sample) / 1000.0,
                    0 if view_id == self.reference_view_id else 1,
                    float(sample.image_xy[0]),
                    float(sample.image_xy[1]),
                    projection,
                    paired=False,
                    source_view_id=view_id,
                )
            )

    def _disable(self, reason: str) -> None:
        self._disabled = True
        self._failure_reason = reason

    def finish(
        self,
        progress_callback: Callable[[int, str], None] | None = None,
        cancellation_check: Callable[[], None] | None = None,
    ) -> CanonicalBallAnalysisOutput:
        def report(progress: int, detail: str) -> None:
            if progress_callback is not None:
                progress_callback(progress, detail)

        report(5, "正在解析击球与弹跳事件")
        observations = sorted(self.observations, key=lambda item: (item.t_sec, item.cam_index))
        observation_times = [item.t_sec for item in observations]
        measurements = sorted(self.measurements, key=lambda item: item.take_timestamp_ms)
        measurement_times = [item.take_timestamp_ms / 1000.0 for item in measurements]
        canonical_points = self._canonical_points()
        events, event_diagnostics = self._resolve_events()
        flights = BallFlightSegmenter(
            ReconstructionConfig(long_loss_gap_frames=max(3, int(round(self.effective_fps * 0.4))))
        ).segment(canonical_points, events)
        BallShotAssembler().assemble(flights, {event.event_id: event for event in events})
        report(15, f"已解析 {len(events)} 个事件和 {len(flights)} 个飞行段")
        segments: list[Reconstructed3DSegment] = []
        metrics_by_segment: dict[str, Any] = {}
        duration_by_segment: dict[str, float] = {}
        segment_windows: list[dict[str, Any]] = []
        hybrid_inputs: list[tuple[Any, Any, list[BallStereoMeasurement]]] = []
        previous_primary_view_id: str | None = None
        if not self._failure_reason:
            for flight in flights:
                if cancellation_check is not None:
                    cancellation_check()
                flight_points = [canonical_points[index] for index in flight.point_indices]
                start_sec = flight_points[0].timestamp_sec
                end_sec = flight_points[-1].timestamp_sec
                segment_observations = observations[
                    bisect_left(observation_times, start_sec - 1e-6):bisect_right(observation_times, end_sec + 1e-6)
                ]
                segment_measurements = measurements[
                    bisect_left(measurement_times, start_sec - 1e-6):bisect_right(measurement_times, end_sec + 1e-6)
                ]
                segment = reconstruct_segment(
                    segment_id=flight.segment_id,
                    observations=segment_observations,
                    max_control_points=8,
                    bounce_end=flight.end_event_type is not None and flight.end_event_type.value == "bounce",
                    stereo_measurements=segment_measurements,
                    cancellation_check=cancellation_check,
                )
                if self.metric_validity == "metric_multiview":
                    segment.samples = [
                        replace(
                            sample,
                            height_source="metric_multiview",
                            height_confidence=(
                                max(0.0, 1.0 - self.height_uncertainty_ft / 2.0)
                                if self.height_uncertainty_ft is not None
                                else sample.height_confidence
                            ),
                            height_uncertainty_ft=self.height_uncertainty_ft,
                        )
                        for sample in segment.samples
                    ]
                    segment.height_quality_reason = (
                        "scene_revision_ready" if segment.height_validity == "valid" else segment.height_quality_reason
                    )
                metrics_by_view = {
                    view_id: compute_view_segment_metrics(
                        view_id,
                        [self.trajectory_points_by_view[view_id][index] for index in flight.point_indices],
                    )
                    for view_id in (self.reference_view_id, self.secondary_view_id)
                }
                main_view = select_main_view(
                    metrics_by_view,
                    previous_primary_view_id=previous_primary_view_id,
                )
                previous_primary_view_id = main_view.primary_view_id
                hybrid_inputs.append((flight, main_view, segment_measurements))
                duration = max(0.001, end_sec - start_sec)
                segments.append(segment)
                duration_by_segment[flight.segment_id] = duration
                if segment.samples:
                    metrics_by_segment[flight.segment_id] = compute_metrics(segment, duration_sec=duration)
                segment_windows.append(
                    {
                        "segment_id": flight.segment_id,
                        "start_sec": start_sec,
                        "end_sec": end_sec,
                        "start_event_id": flight.start_event_id,
                        "end_event_id": flight.end_event_id,
                        "boundary_reason": flight.boundary_reason,
                        "observation_count": len(segment_observations),
                        "primary_view_id": main_view.primary_view_id,
                        "secondary_view_id": main_view.secondary_view_id,
                        "primary_view_reason": main_view.reason,
                        "primary_view_score_margin": main_view.score_margin,
                        "view_metrics": {
                            view_id: metrics.to_dict() for view_id, metrics in metrics_by_view.items()
                        },
                    }
                )
        report(60, f"已重建 {len(segments)} 个球路分段")
        v3 = build_v3_trajectory(
            job_id=self.job_id,
            take_id=self.take_id,
            bounce_source="canonical_reference_view",
            segments=segments,
            landing=None,
            metrics_by_segment=metrics_by_segment,
            duration_by_segment=duration_by_segment,
            scene_calibration_revision=self.scene_calibration_revision,
            metric_validity=self.metric_validity,
            height_uncertainty_ft=self.height_uncertainty_ft,
        )
        v3["events"] = [event_to_payload(event) for event in events]
        base_segments = {segment["segment_id"]: segment for segment in v3.get("segments") or []}
        reconstructed_by_id = {segment.segment_id: segment for segment in segments}
        if self.hybrid_enabled:
            # build_v3_trajectory serializes optimizer samples on a segment-local
            # clock. Hybrid consumers use absolute source-video seconds.
            segment_start_by_id = {
                window["segment_id"]: float(window["start_sec"])
                for window in segment_windows
            }
            for segment_id, payload in base_segments.items():
                start_sec = segment_start_by_id.get(segment_id, 0.0)
                for sample in payload.get("samples") or []:
                    if isinstance(sample.get("timestamp_sec"), (int, float)):
                        sample["timestamp_sec"] = round(start_sec + float(sample["timestamp_sec"]), 6)
                    if isinstance(sample.get("t_sec"), (int, float)):
                        sample["t_sec"] = round(start_sec + float(sample["t_sec"]), 6)
            events_by_id = {event.event_id: event for event in events}
            hybrid_segments = [
                build_hybrid_segment(
                    flight=flight,
                    points_by_view=self.trajectory_points_by_view,
                    events_by_id=events_by_id,
                    main_view=main_view,
                    projections=self.projections,
                    reconstructed_3d=reconstructed_by_id[flight.segment_id],
                    stereo_measurements=segment_measurements,
                    base_3d_payload=base_segments.get(flight.segment_id),
                )
                for flight, main_view, segment_measurements in hybrid_inputs
            ]
            for segment in hybrid_segments:
                target_path = (segment.get("image_paths_by_view") or {}).get(self.reference_view_id) or []
                target_available = any(
                    isinstance(sample, dict)
                    and isinstance(sample.get("image_xy"), (list, tuple))
                    and len(sample.get("image_xy")) >= 2
                    for sample in target_path
                )
                segment["video_overlay"] = {
                    "render_view_id": self.reference_view_id,
                    "available": target_available,
                    "path_source": "native_target_view" if target_available else "unavailable",
                    "reason": None if target_available else "target_view_image_path_missing",
                }
            v3["segments"] = hybrid_segments
            v3["schema_version"] = "reconstructed_ball_trajectory.v4"
            v3["reconstruction_mode"] = "hybrid_segmented"
            # `primary_view_id` 只描述该段的最佳重建证据；视频叠加必须统一到任务
            # reference view，避免把 cam_2 image-space 坐标直接画到 cam_1 视频。
            v3["reference_view_id"] = self.reference_view_id
            v3["render_view_id"] = self.reference_view_id
            v3["video_overlay_policy"] = {
                "window_semantics": "half_open",
                "retention_policy": "single_active_segment",
                "path_coordinate_space": "render_view_id",
            }
            v3["coordinate_semantics"] = {
                **dict(v3.get("coordinate_semantics") or {}),
                "xy": "canonical_court_ft",
                "z": "estimated_multiview_or_visualization_only_height_ft",
                "validity": "per_segment_metric_validity",
                "image_paths": "per_view_image_px_at_real_timestamp",
                "camera_model_source": self.camera_model_source,
                "scene_quality": dict(self.scene_quality),
            }
            if any(segment.get("reconstruction_mode") == "stereo_estimated_3d" for segment in hybrid_segments):
                v3["overall_status"] = "FULL_ESTIMATED_3D"
            elif any(segment.get("reconstruction_mode") != "unavailable" for segment in hybrid_segments):
                v3["overall_status"] = "PARTIAL_3D"
            else:
                v3["overall_status"] = "LANDING_ONLY" if v3.get("landing_point") else "UNAVAILABLE"
            v3["status"] = {
                "FULL_ESTIMATED_3D": "available",
                "PARTIAL_3D": "partial",
                "LANDING_ONLY": "partial",
                "UNAVAILABLE": "unavailable",
            }.get(v3["overall_status"], "unavailable")
            displayable = [segment for segment in hybrid_segments if segment.get("display_eligible") is True]
            v3["display_trajectory_status"] = (
                "available"
                if any(segment["display_level"] in {"high", "medium"} for segment in displayable)
                else "unavailable"
            )
        report(90, "正在整理球路质量与证据产物")
        # Carry the authoritative event/Shot links through both v3 and v4 serialization.
        flights_by_id = {flight.segment_id: flight for flight in flights}
        for payload in v3.get("segments", []):
            flight = flights_by_id.get(payload.get("segment_id"))
            if flight is None:
                continue
            for name in ("shot_id", "hitter_player_id", "hitter_render_slot", "ownership_status",
                         "ownership_confidence", "ownership_source_event_id", "start_event_id", "end_event_id",
                         "boundary_reason"):
                payload[name] = getattr(flight, name)
            payload["start_event_type"] = flight.start_event_type.value if flight.start_event_type else None
            payload["end_event_type"] = flight.end_event_type.value if flight.end_event_type else None

        detail = self._failure_reason or {
            "FULL_ESTIMATED_3D": "双摄三维球路分析完成",
            "PARTIAL_3D": "双摄三维球路部分可用",
            "LANDING_ONLY": "三维球路不可用，当前没有可靠落点",
            "UNAVAILABLE": "没有足够双摄证据生成球路",
        }.get(v3.get("overall_status"), "双摄球路分析完成")
        overall = str(v3.get("overall_status", "UNAVAILABLE"))
        status = "succeeded" if overall == "FULL_ESTIMATED_3D" else (
            "degraded" if overall in {"PARTIAL_3D", "LANDING_ONLY"} else "unavailable"
        )
        if status == "unavailable" and v3.get("display_trajectory_status") in {"available", "degraded"}:
            status = "degraded"
            detail = "双摄三维不足，已生成估算分段球路（仅用于可视化）"
        if self._failure_reason:
            status = "unavailable"
        semantic_accepted_timestamps_ms = [
            float(point.timestamp_sec) * 1000.0
            for points in self.trajectory_points_by_view.values()
            for point in points
            if point.image_xy is not None
        ]
        semantic_metrics = compute_semantic_shadow_metrics(
            self.semantic_snapshots,
            self.semantic_decisions,
            accepted_timestamps_ms=semantic_accepted_timestamps_ms,
        )
        semantic_enabled = self.semantic_provider is not None and self.semantic_policy is not None
        semantic_baseline = {
            "mode": self.semantic_policy.config.mode.value if self.semantic_policy is not None else "disabled",
            "rollout_id": self.semantic_policy.config.rollout_id if self.semantic_policy is not None else None,
            "rollout_enabled": (
                bool(self.semantic_policy.config.enforced_rollout_enabled)
                if self.semantic_policy is not None
                else False
            ),
            "raw_candidate_count": self.counters.get("candidate_count", 0),
            "tracker_accepted_view_observations": self.counters.get("accepted_view_observations", 0),
            "stereo_measurement_count": self.counters.get("stereo_measurements", 0),
            "policy_suppressed_candidate_count": semantic_metrics["effective_suppressed_candidate_count"],
            "formal_tracker_acceptance_delta_vs_shadow": 0 if semantic_enabled and self.semantic_policy.config.mode.value == "shadow" else None,
            "stereo_measurement_delta_vs_shadow": 0 if semantic_enabled and self.semantic_policy.config.mode.value == "shadow" else None,
            "comparison_status": "shadow_same_path" if semantic_enabled and self.semantic_policy.config.mode.value == "shadow" else "not_available",
            "boundary_event_count": len(self.semantic_boundary_events),
            "boundary_action_applied_view_count": sum(
                len(event.get("applied_views") or ()) for event in self.semantic_boundary_events
            ),
        }
        diagnostics = {
            "pipeline": "canonical_tick_ball_stereo.v1",
            "frame_stride": self.frame_stride,
            "time_unit_internal": "seconds",
            "evidence_timestamp_unit": "milliseconds",
            "max_time_gate_ms": self.max_time_gate_ms,
            "max_duration_seconds": self.max_duration_seconds,
            "overall_status": overall,
            "hybrid_enabled": self.hybrid_enabled,
            "stereo_coverage": max((segment.stereo_coverage for segment in segments), default=0.0),
            "reprojection_error_px": min((segment.reprojection_error_px for segment in segments), default=math.inf),
            "prediction_ratio": max((segment.prediction_ratio for segment in segments), default=0.0),
            "event_resolution": event_diagnostics,
            "semantic_policy": {
                "enabled": self.semantic_provider is not None and self.semantic_policy is not None,
                "provider": (
                    self.semantic_provider.diagnostics_snapshot()
                    if self.semantic_provider is not None
                    else {"enabled": False}
                ),
                "snapshot_count": len(self.semantic_snapshots),
                "decision_count": len(self.semantic_decisions),
                "metrics": semantic_metrics,
                "shadow_baseline": semantic_baseline,
                "boundary_events": list(self.semantic_boundary_events),
                "snapshots": [snapshot.to_dict() for snapshot in self.semantic_snapshots],
                "decisions": [decision.to_dict() for decision in self.semantic_decisions],
            },
            "segment_windows": segment_windows,
            "counters": dict(self.counters),
            "candidate_filtering": self.candidate_filtering,
            "pairing_diagnostics": self.pairing_diagnostics,
            "quality_gate_version": QUALITY_GATE_SCHEMA_VERSION,
            "failure_reason": self._failure_reason,
        }
        if self.semantic_policy is not None and self.semantic_policy.config.boundary_eval_enabled:
            diagnostics["semantic_boundary_evaluation"] = build_semantic_boundary_evaluation_payload(
                job_id=self.job_id,
                take_id=self.take_id,
                snapshots=self.semantic_snapshots,
                decisions=self.semantic_decisions,
                evidence_ledger=(
                    self.semantic_provider.diagnostics_snapshot().get("evidence_ledger", [])
                    if self.semantic_provider is not None
                    else []
                ),
                diagnostics=diagnostics,
                reference_boundaries=diagnostics.get("reference_boundaries"),
                frame_stride=self.frame_stride,
                timestamp_provenance={"timestamp_unit": "canonical_take_ms"},
            )
        window_ends = [window["end_sec"] + 1e-6 for window in segment_windows]

        def segment_id_for_time(timestamp_sec: float) -> str | None:
            index = bisect_left(window_ends, timestamp_sec)
            if index < len(segment_windows):
                window = segment_windows[index]
                if window["start_sec"] - 1e-6 <= timestamp_sec:
                    return window["segment_id"]
            return None

        segmented_measurements = [
            replace(
                measurement,
                segment_id=segment_id_for_time(float(measurement.take_timestamp_ms) / 1000.0),
            )
            for measurement in self.measurements
        ]
        segmented_observations = [
            replace(observation, segment_id=segment_id_for_time(observation.t_sec))
            for observation in observations
        ]
        segmented_pairings = [
            {
                **pairing,
                "segment_id": segment_id_for_time(float(pairing["take_timestamp_ms"]) / 1000.0),
            }
            for pairing in [*self.pairings, *self.pairing_diagnostics]
        ]
        evidence = build_stereo_evidence_v1(
            take_id=self.take_id,
            measurements=segmented_measurements,
            pairings=segmented_pairings,
            observations=segmented_observations,
            diagnostics=diagnostics,
            source_context={
                "job_id": self.job_id,
                "clock": "CanonicalAnalysisClock",
                "scene_calibration_revision": self.scene_calibration_revision,
                "camera_model_source": self.camera_model_source,
                "metric_validity": self.metric_validity,
                "height_uncertainty_ft": self.height_uncertainty_ft,
                "scene_quality": dict(self.scene_quality),
            },
        )
        v3["quality_summary"] = {
            "stereo_coverage": diagnostics["stereo_coverage"],
            "reprojection_error_px": diagnostics["reprojection_error_px"],
            "prediction_ratio": diagnostics["prediction_ratio"],
            "measurement_count": len(self.measurements),
            "average_speed_validity": (
                "estimated" if any(metric.average_speed_validity != "unavailable" for metric in metrics_by_segment.values())
                else "unavailable"
            ),
        }
        v3["diagnostics"] = diagnostics
        return CanonicalBallAnalysisOutput(
            v3_trajectory=v3,
            stereo_evidence=evidence,
            diagnostics=diagnostics,
            status=status,
            detail=detail,
        )
