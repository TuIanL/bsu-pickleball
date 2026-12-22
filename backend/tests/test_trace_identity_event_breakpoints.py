import json

import pytest

from scripts import trace_identity_event_breakpoints as trace


def put(root, file, **data):
    (root / file).write_text(json.dumps(data, indent=2), encoding="utf8")


@pytest.fixture
def job(tmp_path):
    root = tmp_path / "job-test"
    root.mkdir()
    entry = dict(canonical_player_id="Player_1", confirmed=True, anchor_timestamp_ms=2000,
                 canonical_end="end_a", global_player_id="g")
    put(root, trace.DIAG, run_id="run", frozen_roster={"anchor_binding_audit": {
        "entries": [entry], "status": "available"}, "status": "available"})
    put(root, trace.AUDIT, entries=[dict(entry, confirmed=False, reason="no_formal_observation")])
    put(root, "roster.json", players=[
        dict(player_id="Player_1", global_player_id="g", mapping_confirmed=True),
        dict(player_id="Player_2", global_player_id="h", mapping_method="slot_fallback")])
    obs = dict(source_frame_index=60, source_track_id=4, view_player_id="local")
    sample = dict(take_timestamp_ms=1000, x_ft=22, y_ft=33, metric_eligible=True,
                  view_observations={"cam_1": obs}, global_player_id="g")
    put(root, trace.FUSED, run_id="run", samples=[
        sample, dict(sample, global_player_id="h", metric_eligible=False), dict(sample, view_observations={})])
    put(root, trace.EVENT, shots=[
        dict(shot_id="shot-1", contact_ms=1000, hitter_player_id="Player_1", source_event_id="hit"),
        dict(shot_id="shot-2", start_ms=1000, hitter_player_id="Player_2"),
        dict(shot_id="shot-3", start_ms=1100, hitter_player_id="Player_3"),
        dict(shot_id="shot-4", start_ms=1200, hitter_player_id="Player_2"),
        dict(shot_id="shot-5", start_ms=1300)],
        rallies=[dict(rally_id="r", start_ms=990), dict(rally_id="r2", start_ms=1120,
                  context=dict(status="available", team_a_players=["Player_2"]))])
    put(root, trace.BALL, events=[dict(event_id="hit", hitter_player_id="Player_2")])
    metric = dict(subject_id="Player_2", evidence_ids=["shot-2"], status="available")
    put(root, "metric_snapshot.json", metrics=[metric])
    put(root, "normalized_metrics.json", metrics=[dict(metric, score_eligibility="display_only")])
    put(root, "performance_insights.json", evidence=[dict(metric, rule_eligibility="eligible")],
        findings=[dict(subject_id="Player_2")])
    return root


def test_audits_eligibility_and_uniqueness(job):
    d = trace.inspect_job(job)
    assert d["counts"]["审计"]["audit_disagreement"] == 1
    assert d["counts"]["审计"]["no_formal_observation"] == 1
    assert d["counts"]["资格"] == dict(eligible_outside=2, opposite_snapshot_end=2, not_eligible=1)
    assert d["counts"]["关联"] == dict(duplicate_global=1, duplicate_slot=1,
                                    duplicate_view_player_id=1, duplicate_source_track_id=1)
    assert d["global_samples"]["g"]["end_b"] == 2
    assert d["first"]["Player_1"]["seconds"] == 1
    assert d["first"]["Player_1"]["views"]["cam_1"]["source_track_id"] == 4


def test_shots_and_consumer_join(job):
    d = trace.inspect_job(job)
    reasons = d["counts"]["Shot/Rally"]
    for reason in ("before_anchor", "no_formal_binding", "unverified_hitter", "no_hitter",
                   "no_contact_sample", "hitter_ineligible", "hit_owner_disagreement",
                   "rally_context_missing", "rally_unverified"):
        assert reasons[reason] == 1
    assert reasons["slot_fallback"] == 2
    assert d["counts"]["消费"] == {"suspect_shot_metric_snapshot.json": 1,
                               "suspect_shot_normalized_metrics.json": 1,
                               "suspect_shot_performance_insights.json": 1,
                               "unverified_metric_snapshot.json": 1, "unverified_evidence": 1,
                               "unverified_findings": 1}


def test_transform_and_binding(job, tmp_path):
    obs = dict(global_player_id="g", local_x_ft=3, local_y_ft=6, canonical_x_ft=17, canonical_y_ft=38)
    binding = dict(visibility="observed", track_id=9)
    put(tmp_path, trace.TRACE, run_id="run", ticks=[dict(
        canonical_tick=30, canonical_timestamp_ms=1000, reference_frame_index=60,
        views=dict(cam_1=dict(observations=[dict(obs, canonical_x_ft=-1)]),
                   cam_2=dict(observations=[obs], bindings={"g": binding, "h": binding})))])
    d = trace.inspect_job(job, tmp_path)
    assert d["views"]["cam_2"]["transform_mismatch"] == 0
    assert d["views"]["cam_2"]["end_b"] == 1
    for k in ("duplicate_binding_track_id", "transform_mismatch", "view_outside"):
        assert d["counts"]["关联"][k] == 1
    put(tmp_path, trace.TRACE, run_id="different")
    with pytest.raises(ValueError):
        trace.inspect_job(job, tmp_path)


def test_missing_and_failure(tmp_path):
    put(tmp_path, trace.EVENT, status="failed", detail="missing module")
    put(tmp_path, "metric_snapshot.json", status="failed", metrics=[])
    d = trace.inspect_job(tmp_path)
    for layer in (trace.FUSED, trace.TRACE, "frozen_roster", trace.AUDIT):
        assert d["layers"][layer] == "该产物不含此层"
    assert "global_samples" not in d
    assert d["counts"]["Shot/Rally"] == {"assembly_failed": 1}
    assert d["counts"]["消费"]["failed_metric_snapshot.json"] == 1


def test_read_only(job, tmp_path):
    def snapshot():
        return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in job.iterdir()}

    before = snapshot()
    alias = tmp_path / "alias"
    alias.symlink_to(job)
    with pytest.raises(ValueError):
        trace.write_report(job, None, alias / "reports")
    out = tmp_path / "reports"
    out.mkdir()
    link = out / "job-test.json"
    link.symlink_to(job / trace.EVENT)
    with pytest.raises(FileExistsError):
        trace.write_report(job, None, out)
    trace.write_report(job, None, tmp_path / "safe")
    assert snapshot() == before


def test_stream_blocks(tmp_path):
    path = tmp_path / "large.json"
    put(tmp_path, path.name, run_id="x", ignored=["z"*1000]*4100, ticks=[{"k": [1]}, {"k": [2]}])
    assert trace.selected(path, {"run_id"}) == {"run_id": "x"}
    assert list(trace.records(path, "ticks")) == [{"k": [1]}, {"k": [2]}]
    assert trace.end(22) == trace.end(-1) == "unknown"
    assert not trace.outside(20, 44)


def test_derived_conflict_and_duplicate_registry(job):
    put(job, "bootstrap_binding_audit_conflict.json", conflicts={"Player_1": {
        "authoritative_confirmed": True, "derived_confirmed": False}})
    put(job, "roster.json", players=[dict(player_id="Player_1", global_player_id=g) for g in ("g", "h")])
    d = trace.inspect_job(job)
    assert d["counts"]["审计"]["derived_audit_conflict"] == 1
    assert d["counts"]["Shot/Rally"]["derived_audit_conflict"] == 1
    assert d["counts"]["审计"]["duplicate_registry_slot"] == 1
    assert d["mappings"]["Player_1"]["global_player_id"] is None


def test_chain_replacement_and_identity_source(job):
    put(job, trace.DIAG, run_id="run", provisional_replacement_events=[{"tick": 7}])
    put(
        job,
        "four_player_identification_quality.json",
        anchor_chain={"Player_1": {"breakpoints": [{"timestamp_ms": 500}]}},
    )
    put(
        job,
        trace.BALL,
        events=[dict(event_id="hit", diagnostics={"identity_source": "bootstrap_binding_audit"})],
    )
    report = trace.inspect_job(job)
    assert report["provisional_replacement_events"] == [{"tick": 7}]
    assert report["anchor_breakpoints"]["Player_1"][0]["timestamp_ms"] == 500
    assert report["hit_identity_sources"]["bootstrap_binding_audit"] == 1
