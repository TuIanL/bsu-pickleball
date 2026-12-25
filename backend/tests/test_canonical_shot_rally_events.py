from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from app.schemas.analysis import AnalysisJobSummary, AnalysisUploadMetadata
from app.schemas.metrics import Heatmap, PerformanceMetrics
from app.schemas.pipeline import AnalysisArtifacts, AnalysisPipelineResult
from app.schemas.shot_rally_events import PRODUCT_REFERENCE_V1, MetricSnapshotArtifact, ShotRallyEventsArtifact
from app.services import canonical_shot_rally_events as composer


def test_frozen_trajectory_identity_map_rejects_display_slot_fallback(tmp_path) -> None:
    """A display-stable roster slot cannot prove a fused global identity."""
    manifest_path = tmp_path / "roster.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": "global-player-roster.v1",
                "players": [
                    {
                        "global_player_id": "global_player_1",
                        "player_id": "Player_1",
                        "mapping_method": "slot_fallback",
                        "mapping_confirmed": True,
                    },
                    {
                        "global_player_id": "global_player_2",
                        "player_id": "Player_2",
                        "mapping_method": "direct_reference_binding",
                        "mapping_confirmed": False,
                    },
                    {
                        "global_player_id": "global_player_3",
                        "player_id": "Player_3",
                        "mapping_method": "direct_reference_association",
                        "mapping_confirmed": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    class Storage:
        def roster_manifest_json_path(self, _job_id: str) -> Path:
            return manifest_path

    roster = {
        "entries": [
            {"canonical_player_id": "Player_1"},
            {"canonical_player_id": "Player_2"},
            {"canonical_player_id": "Player_3"},
        ]
    }
    assert composer._frozen_trajectory_identity_map(Storage(), "job-1", roster) == {
        "global_player_3": "Player_3"
    }


def test_multiview_kitchen_trajectory_prefers_parent_fused_artifact(tmp_path) -> None:
    player_path = tmp_path / "player.json"
    fused_path = tmp_path / "fused.json"
    player = {"players": [{"player_id": "Player_1", "samples": [{"timestamp_ms": 0}]}]}
    fused = {"samples": [{"global_player_id": "global_player_1", "timestamp_seconds": 0.0}]}
    player_path.write_text(json.dumps(player), encoding="utf-8")
    fused_path.write_text(json.dumps(fused), encoding="utf-8")

    class Storage:
        def player_trajectory_json_path(self, _job_id: str) -> Path:
            return player_path

        def fused_trajectory_json_path(self, _job_id: str) -> Path:
            return fused_path

    storage = Storage()
    assert composer._load_kitchen_trajectory(
        SimpleNamespace(id="parent", analysisKind="multiview"), storage
    ) == fused
    assert composer._load_kitchen_trajectory(
        SimpleNamespace(id="single", analysisKind="single_view"), storage
    ) == player


def test_rally_projection_does_not_overwrite_joint_roster_binding_audit(tmp_path) -> None:
    audit_path = tmp_path / "bootstrap_binding_audit.json"
    audit_path.write_text('{"source":"joint-run"}', encoding="utf-8")

    class Storage:
        def bootstrap_binding_audit_json_path(self, _job_id: str) -> Path:
            return audit_path

        def write_json(self, path: Path, payload: dict) -> None:
            path.write_text(json.dumps(payload), encoding="utf-8")

    wrote = composer._persist_bootstrap_binding_audit_if_missing(
        Storage(), "job-1", {"source": "rally-projection"}
    )

    assert wrote is False
    assert json.loads(audit_path.read_text(encoding="utf-8")) == {"source": "joint-run"}


def test_explicit_new_flow_does_not_fallback_to_initial_side(monkeypatch) -> None:
    monkeypatch.setattr(
        composer,
        "_load_rally_boundaries",
        lambda _capture_take_id: ([{"rally_id": "rally-0001", "ordinal": 1, "start_ms": 0, "end_ms": 3000}], []),
    )
    payload = _payload([_segment("flight-1", "shot-001", "hit-1", 1.0)], event_times={"hit-1": 1.0})

    legacy = composer.build_shot_rally_events(
        job_id="job-legacy",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="ct-1",
    )
    new = composer.build_shot_rally_events(
        job_id="job-new",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="ct-1",
        rally_context_mode="new",
    )

    assert legacy.shots[0].team_id == "team_near"
    assert new.shots[0].team_id is None
    assert any("正式 Team A/B 不可用" in item for item in new.shots[0].diagnostics)


def _segment(
    segment_id: str,
    shot_id: str,
    event_id: str,
    timestamp_sec: float,
    *,
    player_id: str | None = "Player_1",
    ownership_status: str = "confirmed",
) -> dict:
    return {
        "segment_id": segment_id,
        "shot_id": shot_id,
        "start_event_id": event_id,
        "start_event_type": "hit",
        "status": "reconstructed",
        "quality": {"overall": 0.8, "display_level": "high"},
        "hitter_player_id": player_id,
        "ownership_status": ownership_status,
        "ownership_confidence": 0.9 if player_id else None,
        "samples": [
            {"timestamp_sec": timestamp_sec, "court_xy": [2.0, 5.0], "source": "detected", "confidence": 0.9},
            {"timestamp_sec": timestamp_sec + 0.2, "court_xy": [3.0, 7.0], "source": "detected", "confidence": 0.9},
        ],
    }


def _payload(segments: list[dict], *, event_times: dict[str, float]) -> dict:
    return {
        "schema_version": "reconstructed_ball_trajectory.v2",
        "job_id": "job-canonical-test",
        "status": "available",
        "detail": "fixture",
        "player_roster": [
            {"player_id": "Player_1", "render_slot": "near_1", "initial_side": "near"},
            {"player_id": "Player_2", "render_slot": "far_1", "initial_side": "far"},
        ],
        "events": [
            {
                "event_id": event_id,
                "event_type": "hit",
                "timestamp_sec": timestamp,
                "confidence": 0.9,
            }
            for event_id, timestamp in event_times.items()
        ],
        "segments": segments,
    }


def test_shot_contact_uses_chronological_segment_not_lexical_id() -> None:
    payload = _payload([
        _segment("flight-10", "shot-1", "bounce-1", 2.0),
        _segment("flight-9", "shot-1", "hit-1", 1.0),
    ], event_times={"hit-1": 1.0, "bounce-1": 2.0})
    artifact = composer.build_shot_rally_events(
        job_id="job-test", video_id="video-test", match_format="doubles",
        reconstructed_payload=payload,
    )
    assert artifact.shots[0].contact_ms == 1000


def test_composer_deduplicates_segments_and_preserves_uncertainty() -> None:
    payload = _payload(
        [
            _segment("flight-1", "shot-001", "hit-1", 1.0),
            _segment("flight-2", "shot-001", "hit-1", 1.2),
            _segment("flight-3", "shot-002", "hit-2", 2.0, player_id=None, ownership_status="ambiguous"),
            {"segment_id": "flight-missing", "shot_id": None, "samples": []},
        ],
        event_times={"hit-1": 1.0, "hit-2": 2.0},
    )

    events = composer.build_shot_rally_events(
        job_id="job-canonical-test",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        generated_at="2026-08-24T00:00:00+00:00",
    )

    assert events.status == "available"
    assert [shot.shot_id for shot in events.shots] == ["shot-001", "shot-002"]
    assert events.diagnostics.duplicate_shot_ids == ["shot-001"]
    assert events.diagnostics.missing_shot_ids == ["flight-missing"]
    assert events.shots[0].rally_id is None
    assert events.shots[0].ordinal_in_rally is None
    assert events.shots[1].ownership_status == "ambiguous"
    assert events.shots[1].hitter_player_id is None
    assert events.shots[0].trajectory.path_distance_ft == 6.708


def test_composer_publishes_volleys_but_never_on_the_serve(monkeypatch) -> None:
    monkeypatch.setattr(
        composer,
        "_load_rally_boundaries",
        lambda _capture_take_id: ([{"rally_id": "rally-0001", "ordinal": 1, "start_ms": 900, "end_ms": 4500}], []),
    )
    payload = _payload(
        [_segment(f"flight-{i}", f"shot-00{i}", f"hit-{i}", float(i)) for i in range(1, 5)],
        event_times={f"hit-{i}": float(i) for i in range(1, 5)},
    )
    for event, is_volley in zip(payload["events"], (True, False, True, None), strict=True):
        event["diagnostics"] = {"volley": {"is_volley": is_volley, "reason": "fixture"}}

    events = composer.build_shot_rally_events(
        job_id="job-canonical-test",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="ct-1",
    )

    assert [shot.is_volley for shot in events.shots] == [None, False, True, None]
    assert events.shots[2].provenance["volley_detection"]["reason"] == "fixture"


def test_composer_uses_authoritative_rally_boundaries_and_stable_ordinals(monkeypatch) -> None:
    monkeypatch.setattr(
        composer,
        "_load_rally_boundaries",
        lambda _capture_take_id: (
            [
                {
                    "rally_id": "rally-0001",
                    "ordinal": 1,
                    "start_ms": 900,
                    "end_ms": 3500,
                }
            ],
            [],
        ),
    )
    segments = [
        _segment("flight-1", "shot-001", "hit-1", 1.0),
        _segment("flight-2", "shot-002", "hit-2", 2.0, player_id="Player_2"),
        _segment("flight-3", "shot-003", "hit-3", 3.0, player_id="Player_1"),
    ]
    payload = _payload(segments, event_times={"hit-1": 1.0, "hit-2": 2.0, "hit-3": 3.0})
    first = composer.build_shot_rally_events(
        job_id="job-canonical-test",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="ct-1",
        generated_at="2026-08-24T00:00:00+00:00",
    )
    second = composer.build_shot_rally_events(
        job_id="job-canonical-test",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="ct-1",
        generated_at="2026-08-24T00:00:00+00:00",
    )

    assert [shot.ordinal_in_rally for shot in first.shots] == [1, 2, 3]
    assert [shot.stage for shot in first.shots] == ["serve", "return", "third"]
    assert first.model_dump(exclude={"generated_at"}) == second.model_dump(exclude={"generated_at"})

    snapshot = composer.build_metric_snapshot(
        first,
        match_format="singles",
        generated_at="2026-08-24T00:00:00+00:00",
    )
    third = next(
        metric
        for metric in snapshot.metrics
        if metric.metric_key == "third_shot_count" and metric.scope == "match"
    )
    doubles = next(metric for metric in snapshot.metrics if metric.metric_key == "doubles_cooperation")
    assert third.value == 1
    assert third.evidence_ids == ["shot-003"]
    assert doubles.status == "not_applicable"
    assert doubles.value is None
    assert snapshot.thresholds == PRODUCT_REFERENCE_V1
    valid_evidence_ids = {shot.shot_id for shot in first.shots} | {rally.rally_id for rally in first.rallies}
    valid_evidence_ids.add("shot-rally-events.v1")
    assert all(
        evidence_id in valid_evidence_ids
        for metric in snapshot.metrics
        for evidence_id in metric.evidence_ids
    )


def test_composer_prefers_bound_formal_window_plan_over_legacy_timeline(monkeypatch) -> None:
    monkeypatch.setattr(
        composer,
        "_load_rally_boundaries",
        lambda _capture_take_id: (
            [{"rally_id": "manual-rally", "ordinal": 1, "start_ms": 0, "end_ms": 5000}],
            [],
        ),
    )
    payload = _payload(
        [_segment("flight-1", "shot-001", "hit-1", 2.0)],
        event_times={"hit-1": 2.0},
    )
    events = composer.build_shot_rally_events(
        job_id="job-formal-plan",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="take-formal",
        formal_window_plan=[
            {"segment_id": "seg-formal-1", "ordinal": 1, "start_ms": 1500, "end_ms": 2500}
        ],
    )
    assert [rally.rally_id for rally in events.rallies] == ["seg-formal-1"]
    assert events.rallies[0].provenance == "formal_segmentation_plan"
    assert events.shots[0].rally_id == "seg-formal-1"
    assert events.provenance["rally_authority"] == "formal_segmentation_plan"


def test_formal_empty_window_plan_is_not_replaced_by_manual_timeline(monkeypatch) -> None:
    monkeypatch.setattr(
        composer,
        "_load_rally_boundaries",
        lambda _capture_take_id: (
            [{"rally_id": "manual-rally", "ordinal": 1, "start_ms": 0, "end_ms": 5000}],
            [],
        ),
    )
    payload = _payload([], event_times={})
    events = composer.build_shot_rally_events(
        job_id="job-formal-empty",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload=payload,
        capture_take_id="take-formal",
        formal_window_plan=[],
    )
    assert events.rallies == []
    assert events.provenance["rally_authority"] == "formal_segmentation_plan"


def test_metric_snapshot_does_not_turn_zero_denominator_into_zero_rate(monkeypatch) -> None:
    monkeypatch.setattr(composer, "_load_rally_boundaries", lambda _capture_take_id: ([], []))
    events = composer.build_shot_rally_events(
        job_id="job-empty",
        video_id="video-1",
        match_format="doubles",
        reconstructed_payload={
            "schema_version": "reconstructed_ball_trajectory.v2",
            "status": "no_candidates",
            "detail": "没有可重建的清洗轨迹",
            "events": [],
            "segments": [],
        },
        generated_at="2026-08-24T00:00:00+00:00",
    )
    snapshot = composer.build_metric_snapshot(events, match_format="doubles", generated_at="2026-08-24T00:00:00+00:00")
    shot_count = next(metric for metric in snapshot.metrics if metric.metric_key == "shot_count")
    rally_count = next(metric for metric in snapshot.metrics if metric.metric_key == "rally_count")
    assert shot_count.value is None
    assert shot_count.status == "insufficient_evidence"
    assert rally_count.value is None
    assert rally_count.status == "insufficient_evidence"


def test_artifact_envelopes_keep_empty_arrays_and_all_degradation_states() -> None:
    states = ["available", "skipped", "insufficient_evidence", "not_applicable", "unavailable", "failed"]
    for state in states:
        events = ShotRallyEventsArtifact(
            job_id="job-status",
            status=state,
            detail=f"{state} detail",
            generated_at="2026-08-24T00:00:00+00:00",
        )
        snapshot = MetricSnapshotArtifact(
            job_id="job-status",
            status=state,
            detail=f"{state} detail",
            generated_at="2026-08-24T00:00:00+00:00",
        )
        assert events.rallies == []
        assert events.shots == []
        assert snapshot.metrics == []


class _FakeStorage:
    def __init__(self, root: Path) -> None:
        self.root = root

    def resolve_capture_job_root(self, _job_id: str, _capture_take_id: str | None = None) -> None:
        return None

    def reconstructed_ball_trajectory_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "reconstructed_ball_trajectory.json"

    def serve_events_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "serve_events.json"

    def shot_rally_events_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "shot_rally_events.json"

    def shot_landings_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "shot_landings.json"

    def player_render_trajectory_path(self, job_id: str) -> Path:
        return self.root / job_id / "player_render_trajectory.json"

    def fused_trajectory_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "fused_player_trajectory.json"

    def metric_snapshot_json_path(self, job_id: str) -> Path:
        return self.root / job_id / "metric_snapshot.json"

    def output_json_path(self, job_id: str) -> Path:
        return self.root / f"{job_id}.json"

    def write_json(self, path: Path, payload: dict) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def publicize_pipeline_result(self, result: AnalysisPipelineResult) -> AnalysisPipelineResult:
        return result


def test_generate_and_persist_updates_result_artifacts_without_blocking_pipeline(tmp_path: Path) -> None:
    storage = _FakeStorage(tmp_path)
    job = AnalysisJobSummary(
        id="job-persist-canonical",
        status="completed",
        canonicalStatus="succeeded",
        displayStatus="completed",
        stage="report",
        progress=100,
        createdAt="2026-08-24T00:00:00+00:00",
        updatedAt="2026-08-24T00:00:00+00:00",
        metadata=AnalysisUploadMetadata(
            fileName="match.mp4",
            matchTitle="Canonical",
            venue="Court",
            matchDate="2026-08-24",
            matchFormat="singles",
            cameraAngle="elevated",
            athleteLabel="Player 1",
            level="MVP",
        ),
        stages=[],
        analysisMode="real",
        videoId="video-1",
        calibrationId="cal-1",
    )
    result = AnalysisPipelineResult(
        job_id=job.id,
        video_id=job.videoId,
        calibration_id=job.calibrationId,
        status="completed",
        generated_at=datetime(2026, 8, 24, tzinfo=UTC),
        stages=[],
        tracks=[],
        metrics=PerformanceMetrics(
            distances=[],
            speeds=[],
            kitchen_dwell=[],
            doubles_spacing=[],
            heatmap=Heatmap(rows=1, cols=1, cells=[]),
        ),
        artifacts=AnalysisArtifacts(),
        message="completed",
    )
    storage.write_json(
        storage.reconstructed_ball_trajectory_json_path(job.id),
        _payload([_segment("flight-1", "shot-001", "hit-1", 1.0)], event_times={"hit-1": 1.0}),
    )

    updated, events, snapshot = composer.generate_and_persist_canonical_events(job, result, storage=storage)

    assert events.status == "available"
    assert snapshot.schema_version == "metric-snapshot.v1"
    assert updated.artifacts.shot_rally_events_status == "available"
    assert updated.artifacts.metric_snapshot_status == "available"
    assert storage.shot_rally_events_json_path(job.id).exists()
    assert storage.metric_snapshot_json_path(job.id).exists()
    persisted = AnalysisPipelineResult.model_validate(
        json.loads(storage.output_json_path(job.id).read_text())
    )
    assert persisted.job_id == job.id


def _landing_publish_fixture(kind: str = "single_view") -> tuple[AnalysisJobSummary, AnalysisPipelineResult]:
    job = AnalysisJobSummary(
        id=f"job-landing-{kind}", status="completed", canonicalStatus="succeeded",
        displayStatus="completed", stage="report", progress=100,
        createdAt="2026-09-21T00:00:00+00:00", updatedAt="2026-09-21T00:00:00+00:00",
        metadata=AnalysisUploadMetadata(fileName="match.mp4", matchTitle="Landing", venue="Court",
            matchDate="2026-09-21", matchFormat="singles", cameraAngle="elevated", athleteLabel="Player 1", level="MVP"),
        stages=[], analysisMode="real", analysisKind=kind, videoId="video-landing", calibrationId="cal-1",
    )
    result = AnalysisPipelineResult(
        job_id=job.id, video_id=job.videoId, calibration_id=job.calibrationId, status="completed",
        generated_at=datetime(2026, 9, 21, tzinfo=UTC), stages=[], tracks=[],
        metrics=PerformanceMetrics(distances=[], speeds=[], kitchen_dwell=[], doubles_spacing=[], heatmap=Heatmap(rows=1, cols=1, cells=[])),
        artifacts=AnalysisArtifacts(), message="completed",
    )
    return job, result


def test_landing_publication_single_multiview_empty_and_missing_input(tmp_path: Path) -> None:
    for kind, trajectory_method in (("single_view", "player_render_trajectory_path"), ("multiview", "fused_trajectory_json_path")):
        storage = _FakeStorage(tmp_path / kind)
        job, result = _landing_publish_fixture(kind)
        storage.write_json(getattr(storage, trajectory_method)(job.id), {"samples": []})
        updated, _events, _snapshot = composer.generate_and_persist_canonical_events(job, result, storage=storage)
        assert updated.status == "completed"
        assert updated.artifacts.shot_landings_status == "unavailable"
        assert updated.artifacts.shot_landings_url
        payload = json.loads(storage.shot_landings_json_path(job.id).read_text())
        assert payload["landings"] == []
        assert payload["schema_version"] == "shot-landings.v1"


def test_landing_composer_exception_does_not_fail_pipeline(tmp_path: Path, monkeypatch) -> None:
    storage = _FakeStorage(tmp_path)
    job, result = _landing_publish_fixture()
    storage.write_json(storage.reconstructed_ball_trajectory_json_path(job.id), _payload([], event_times={}))
    monkeypatch.setattr(composer, "build_shot_landings", lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("landing boom")))

    updated, events, _snapshot = composer.generate_and_persist_canonical_events(job, result, storage=storage)

    assert updated.status == "completed"
    assert events.status == "available"
    assert updated.artifacts.shot_landings_status == "failed"
    assert "landing boom" in (updated.artifacts.shot_landings_detail or "")
    assert updated.artifacts.shot_landings_json_path is None
    assert updated.artifacts.shot_landings_url is None


def test_landing_trajectory_maps_confirmed_global_identity_without_mutating_artifact(tmp_path):
    from app.services.shot_landings import hitter_side_at_contact
    fused_path = tmp_path / "fused.json"
    fused = {"samples": [
        {"global_player_id": "global_player_2", "take_timestamp_ms": 1000,
         "x_ft": 5, "y_ft": 8, "metric_eligible": True},
        {"global_player_id": "global_player_1", "take_timestamp_ms": 1000,
         "x_ft": 5, "y_ft": 35, "metric_eligible": True},
        {"global_player_id": "global_player_2", "take_timestamp_ms": 1100,
         "x_ft": 5, "y_ft": 35, "metric_eligible": False},
        {"global_player_id": "global_player_2", "take_timestamp_ms": 1200,
         "x_ft": 5, "y_ft": 35, "metric_eligible": True, "identity_status": "quarantined"},
    ]}
    fused_path.write_text(json.dumps(fused), encoding="utf-8")
    storage = SimpleNamespace(fused_trajectory_json_path=lambda _: fused_path)
    job = SimpleNamespace(id="job-landing", analysisKind="multiview")
    payload = composer._load_landing_trajectory(job, storage, {"global_player_2": "Player_1"})
    assert len(payload["samples"]) == 1
    assert hitter_side_at_contact(payload, "Player_1", 1000) == "near"
    assert composer._load_landing_trajectory(job, storage)["samples"] == []
    assert json.loads(fused_path.read_text()) == fused


def test_stroke_failure_keeps_canonical_events(tmp_path, monkeypatch):
    from app.services import stroke_labels

    def fail(*args):
        raise RuntimeError("optional pass failed")

    job, result = _landing_publish_fixture()
    storage = _FakeStorage(tmp_path)
    storage.write_json(
        storage.reconstructed_ball_trajectory_json_path(job.id),
        _payload([_segment("flight-1", "shot-001", "hit-1", 1.0)], event_times={"hit-1": 1.0}),
    )
    monkeypatch.setattr(stroke_labels, "classify", fail)
    _, events, _ = composer.generate_and_persist_canonical_events(job, result, storage=storage)
    assert events.status == "available"
    assert events.shots[0].contact_ms == 1000
    assert storage.shot_rally_events_json_path(job.id).exists()


def test_multiview_publication_writes_stroke_labels(tmp_path, monkeypatch):
    from app.services import stroke_labels

    seen = {}

    def label(events, overlay, paths, settings):
        seen.update(overlay=overlay, paths=paths)
        events["shots"][0]["stroke_type"] = "forehand"
        return events

    job, result = _landing_publish_fixture("multiview")
    storage = _FakeStorage(tmp_path)
    storage.fused_player_overlay_json_path = lambda job_id: tmp_path / job_id / "fused_player_overlay.json"
    storage.write_json(storage.fused_player_overlay_json_path(job.id), {"views": {"cam_1": {}, "cam_2": {}}})
    storage.write_json(
        storage.reconstructed_ball_trajectory_json_path(job.id),
        _payload([_segment("flight-1", "shot-001", "hit-1", 1.0)], event_times={"hit-1": 1.0}),
    )
    monkeypatch.setattr(stroke_labels, "classify", label)
    _, events, _ = composer.generate_and_persist_canonical_events(job, result, storage=storage)

    assert seen == {"overlay": {"views": {"cam_1": {}, "cam_2": {}}}, "paths": {}}
    assert events.shots[0].stroke_type == "forehand"
    stored = json.loads(storage.shot_rally_events_json_path(job.id).read_text())
    assert stored["shots"][0]["stroke_type"] == "forehand"
