from types import SimpleNamespace as NS
import pytest

from app.vision.multiview.association_global import GlobalPlayerAssociator, JointObservation
from app.vision.multiview.global_state import GlobalPlayerRegistry
from app.vision.player_tracking_engine.four_player_quality import (
    build_quality_from_joint_artifacts,
    compare_quality,
)
from app.services import canonical_shot_rally_events as events


BODY = [0, 0, 60, 180]
CROP = [3, 2, 60, 105]


def seen(view, y, box, track=1, status="detected"):
    return JointObservation(
        view, 0, 0, 5, y, canonical_x_ft=5, canonical_y_ft=y, bbox=box, track_id=track, tracking_status=status
    )


@pytest.mark.parametrize("box,n", [(CROP, 1), ([20, 2, 80, 180], 2), ([2, 32, 60, 152], 2)])
def test_nested_box_is_one_body(box, n):
    from app.vision.multiview.nested_observation_guard import duplicate_ids

    pair = [seen("a", 0, BODY, 2), seen("a", -7, box, 1)]
    assert len(pair) - len(duplicate_ids(pair)) == n


@pytest.mark.parametrize(
    "peer,status,kept",
    [
        (None, "detected", "body"),  # one camera: the crop lost its legs
        (0, "detected", "body"),
        (-7, "detected", "crop"),  # the full box ends on the net post, not on the feet
        (-7, "candidate", "crop"),
        (-3, "detected", "body"),  # the other camera cannot tell them apart
        (30, "detected", "body"),  # nobody near either box
        (None, "candidate", "body"),
    ],
)
def test_nested_choice_follows_clear_evidence(peer, status, kept):
    from app.vision.multiview.nested_observation_guard import duplicate_ids

    body, crop = seen("a", 0, BODY, 2), seen("a", -7, CROP, 1, status)
    others = [] if peer is None else [seen("b", peer, BODY)]
    assert duplicate_ids([body, crop, *others]) == {id(crop if kept == "body" else body)}


def test_nested_choice_keeps_the_formal_track_without_clear_evidence():
    from app.vision.multiview.nested_observation_guard import duplicate_ids

    body, crop = seen("a", 0, BODY, 2, "candidate"), seen("a", -7, CROP, 1)
    assert duplicate_ids([body, crop]) == {id(body)}
    # Near-equal boxes must not swap tracks from one tick to the next.
    one, two = seen("a", 0, [0, 0, 60, 180], 4), seen("a", 0, [0, 0, 60, 181], 9)
    assert duplicate_ids([one, two]) == duplicate_ids([two, one]) == {id(two)}


def test_nested_joint_peer():
    from app.vision.multiview.nested_observation_guard import duplicate_ids

    a, b, c = [
        JointObservation(v, 0, 0, x, 8, canonical_x_ft=x, canonical_y_ft=8, bbox=[0, 0, 60, h], track_id=i)
        for i, (v, x, h) in enumerate([("a", 5, 180), ("a", 12, 105), ("b", 5, 180)])
    ]
    assert duplicate_ids([a, b, c]) == {id(b)}


@pytest.mark.parametrize("guard", [None, "sideline", "ambiguous", "full", "stale", "uncertain"])
def test_dual(guard):
    registry = GlobalPlayerRegistry(
        frozen_player_end_by_id={f"Player_{i}": "end_a" if i < 3 else "end_b" for i in range(1, 5)}
    )
    for i in range(3 if guard == "full" else 1):
        st = registry.ensure(f"global_player_{i + 1}")
        st.roster_status = "provisional"
        st.roster_end = "end_a"
        st.last_seen_s = -2 if guard == "stale" else 0
    assoc = GlobalPlayerAssociator(registry)
    updates = []
    for tick in range(1, 5):
        observations = [
            JointObservation(
                v,
                tick,
                tick * 33,
                5,
                8,
                canonical_x_ft=5,
                canonical_y_ft=8,
                track_id=i + 1,
                confidence=0.9,
                tracking_status="candidate",
                roster_admission_eligible=guard != "sideline",
            )
            for i, v in enumerate("aba" if guard == "ambiguous" else "ab")
        ]
        updates = []
        assoc._recover_from_unmatched_evidence(
            observations,
            timestamp_s=tick / 30,
            tick=tick,
            predictions={"global_player_1": (5, 8, 9 if guard == "uncertain" else 1)},
            updates=updates,
            available_views={"a", "b"},
        )
    assert len(updates) == (0 if guard else 2)


def entry():
    return dict(
        confirmed=True,
        global_player_id="g",
        canonical_player_id="Player_3",
        formal_canonical_player_id="Player_3",
        anchor_timestamp_ms=100,
        source_view_id="a",
        tracklet_lineage_id="a:track:2",
    )


def sample(t, i, j):
    return dict(
        global_player_id="g",
        take_timestamp_ms=t,
        timestamp_seconds=t / 1000,
        x_ft=4,
        y_ft=5,
        identity_status="confirmed_observed",
        metric_eligible=True,
        contributing_views=["a", "b"],
        view_observations={
            v: dict(
                source_track_id=k,
                view_player_id="Player_1",
                tracklet_lineage_id=f"{v}:track:{k}",
                bbox=[0, 0, 40, 100],
            )
            for v, k in zip("ab", [i, j])
        },
    )


@pytest.mark.parametrize("crowd,j,verified", [(True, 1, False), (False, 1, True), (True, 2, True)])
def test_chain(crowd, j, verified):
    from app.vision.multiview.anchor_chain import verify

    rows = [sample(0, 1, j), sample(100, 2, 2)]
    frames = {
        s["take_timestamp_ms"]: {
            v: {str(o["source_track_id"]): [4, 5, o["bbox"]]} for v, o in s["view_observations"].items()
        }
        for s in rows
    }
    if crowd:
        frames[0]["a"]["9"] = [4.2, 5, [25, 0, 65, 100]]
    report = verify(rows, [entry()], frames)["Player_3"]
    assert report["verified_start_ms"] == (0 if verified else 100)
    assert rows[0]["metric_eligible"] == verified
    if not verified:
        assert rows[0]["identity_status"] == "unverified_pre_anchor"
    elif crowd:
        assert rows[0]["contributing_views"] == ["b"]


@pytest.mark.parametrize(
    "resume,taken,rally,start",
    [(800, False, 0, 800), (300, False, 0, 2000), (800, True, 0, 2000), (800, False, 1950, 2000)],
    ids=["brief", "too_long", "track_was_someone_else", "before_first_rally"],
)
def test_box_briefly_on_another_player(resume, taken, rally, start):
    from app.vision.multiview.anchor_chain import verify

    # The box sits on neighbour "h" (track 5) at 1900 ms, then the walk meets track 2 again.
    rows = [sample(resume, 2, 1), sample(1900, 5, 1), sample(2000, 2, 1)]
    others = [dict(sample(t, 5, 1), global_player_id="h") for t in (1800, 2000)]
    if taken:
        others.append(dict(sample(1850, 2, 1), global_player_id="h"))
    for s in rows + others:
        s["contributing_views"] = ["a"]
    # At the seed, view "b" still holds h's track without being used for the position.
    rows[1]["view_observations"]["b"]["source_track_id"] = 8
    rows[1]["contributing_views"] = ["a", "b"]
    rows[2]["view_observations"]["b"]["source_track_id"] = 8
    frames = {
        t: {"a": {"2": [4, 5, [0, 0, 40, 100]], "5": [5, 5, [25, 0, 65, 100]]}}
        for t in (resume, 1800, 1850, 1900, 2000)
    }
    seed = dict(entry(), anchor_timestamp_ms=2000)
    report = verify(rows + others, [seed], frames, detours_from_ms=rally)["Player_3"]
    assert report["verified_start_ms"] == start
    assert rows[1]["identity_status"] == "unverified_pre_anchor"
    assert rows[0]["metric_eligible"] == (start == resume)
    if start == resume:
        assert report["breakpoints"][0]["rejoined_ms"] == resume
        assert [d["reason"] for d in report["downgraded"]] == ["detour"]
        assert rows[2]["excluded_identity_views"] == ["b"]


@pytest.mark.parametrize("owner,hidden", [("h", True), (None, False)])
def test_ignored_box_on_another_players_track_is_hidden(owner, hidden):
    from app.vision.multiview.anchor_chain import verify

    # View "a" was not used for the position, but still holds a box for this player.
    early, seed = sample(0, 7, 2), sample(100, 2, 2)
    early["contributing_views"] = ["b"]
    rows = [early, seed]
    if owner:
        other = dict(sample(200, 7, 9), global_player_id=owner)
        other["contributing_views"] = ["a"]
        rows.append(other)
    frames = {
        s["take_timestamp_ms"]: {
            v: {str(o["source_track_id"]): [4, 5, o["bbox"]]} for v, o in s["view_observations"].items()
        }
        for s in rows
    }
    verify(rows, [entry()], frames)
    assert early["identity_verified"]
    assert early["contributing_views"] == ["b"]
    assert early.get("excluded_identity_views", []) == (["a"] if hidden else [])


@pytest.mark.parametrize(
    "formal,manual,start,expected",
    [(True, True, 0, 2000), (False, True, 0, 3000), (False, False, 500, 500), (True, False, 2500, 2500)],
)
def test_boundary(monkeypatch, formal, manual, start, expected):
    monkeypatch.setattr(
        events,
        "_load_bound_formal_boundaries",
        lambda *_: ([dict(start_ms=2000, end_ms=4000)], []) if formal else None,
    )
    monkeypatch.setattr(
        events,
        "_load_rally_boundaries",
        lambda *_: ([dict(start_ms=3000, end_ms=4000)] if manual else [], []),
    )
    assert (
        events.evaluation_window(NS(metadata=NS(capture_take_id="c")), None, start, 9000)["start_ms"]
        == expected
    )


def test_quality():
    def build(start):
        return build_quality_from_joint_artifacts(
            job_id="x",
            roster={},
            trajectory={"evaluation_window": {"start_ms": start}, "samples": []},
            runtime_diagnostics={"processed_tick_timestamps_ms": list(range(0, 10001, 100))},
        )

    assert build(9000).verdict == "unavailable"
    assert build(2000).attempted_ticks == 81
    assert compare_quality(build(0), build(2000)).verdict == "unavailable"


@pytest.mark.parametrize("view,verified", [("a", True), ("b", True), ("b", False)])
def test_roster_hit(view, verified):
    from app.vision.multiview.roster_hits import attribute

    s = sample(100, 2, 2)
    s["identity_verified"] = verified
    hit = dict(
        event_type="hit",
        timestamp_sec=0.1,
        diagnostics={"view_id": view},
        image_xy=[20, 45],
        event_id="h",
        hitter_player_id="Player_1",
    )
    seg = dict(start_event_id="h", hitter_player_id="Player_1")
    attribute(dict(events=[hit], segments=[seg]), [s], [entry()])
    assert hit["hitter_player_id"] == seg["hitter_player_id"] == ("Player_3" if verified else None)
    assert hit["ownership_status"] == ("confirmed" if verified else "unassigned")


def test_roster_hit_tie_and_missing():
    from app.vision.multiview.roster_hits import attribute

    rows = [dict(sample(100, 2, 2), global_player_id=g, identity_verified=True) for g in ("g", "h")]
    audit = [
        entry(),
        dict(
            entry(),
            global_player_id="h",
            canonical_player_id="Player_4",
            formal_canonical_player_id="Player_4",
        ),
    ]
    hit = dict(
        event_type="hit", timestamp_sec=0.1, diagnostics={"view_id": "b"}, image_xy=[20, 45], event_id="h"
    )
    attribute(dict(events=[hit]), rows, audit)
    assert hit["ownership_status"] == "ambiguous"
    rows[1]["view_observations"]["b"].pop("bbox")
    attribute(dict(events=[hit]), rows, audit)
    assert hit["hitter_player_id"] == "Player_3"
    assert len(hit["attribution"]["candidate_scores"]) == 1


def test_metric_start():
    from app.vision.multiview.anchor_chain import personal_samples

    rows = [dict(sample(t, 2, 2), identity_verified=t >= 100) for t in (0, 100, 200)]
    assert personal_samples(rows, 200) == rows[2:]
    assert personal_samples(rows, 0) == rows[1:]


def test_overlay_cannot_reintroduce_unverified_from_projection():
    from app.vision.multiview.fused_overlay_builder import FusedPlayerOverlayBuilder
    from app.vision.multiview.fused_overlay_bundle import JointOverlayEvidenceBundle

    b = JointOverlayEvidenceBundle(
        roster_map={"g": "Player_3"},
        identity_start_ms_by_global={"g": 100},
        fused_samples={"g": {2: {"identity_status": "unverified_pre_anchor"}}},
    )
    builder = FusedPlayerOverlayBuilder()
    for i in (0, 2):
        assert (
            builder._decide_display_entity(bundle=b, tick=None, gid="g", frame_index=i, now_ms=i * 100)
            is None
        )


def test_interpolated_needs_brackets_and_recovered_needs_track():
    from app.vision.multiview.anchor_chain import verify

    rows = [sample(t, 2, 2) for t in (0, 50, 100)]
    rows[1].update(contributing_views=[], identity_status="interpolated")
    rows[0].update(identity_status="confirmed_recovered", observation_origin="offline_refinement")
    verify(rows, [entry()], {t: {"a": {"2": [4, 5, None]}} for t in (0, 100)})
    assert all(s["identity_verified"] for s in rows)
    rows[0].update(contributing_views=[])
    verify(rows, [entry()], {100: {"a": {"2": [4, 5, None]}}})
    assert not any(s["metric_eligible"] for s in rows[:2])


def test_snapshot_counts_only_confirmed_shots_inside_rallies():
    from app.schemas.shot_rally_events import ShotRallyEventsArtifact

    payload = dict(
        job_id="j",
        video_id="v",
        status="available",
        detail="",
        generated_at="now",
        rallies=[dict(rally_id="r", provenance="manual_timeline", ordinal=1, start_ms=150, end_ms=300)],
        shots=[
            dict(
                shot_id=str(t),
                rally_id="r" if 150 <= t < 300 else None,
                start_ms=t,
                end_ms=t + 10,
                contact_ms=t,
                hitter_player_id="Player_3",
                ownership_status="confirmed" if t != 225 else "ambiguous",
            )
            for t in [100, 200, 225, 350]
        ],
    )
    snapshot = events.build_metric_snapshot(
        ShotRallyEventsArtifact.model_validate(payload), match_format="doubles"
    )
    assert next(
        m for m in snapshot.metrics if m.scope == "player" and m.metric_key == "shot_count"
    ).evidence_ids == ["200"]


def test_verified_gate_counts_pause_and_rejects_tampered_sample():
    rows = [
        dict(
            sample(t, 2, 2),
            identity_verified=t >= 1000,
            identity_status="confirmed_observed" if t >= 1000 else "unverified_pre_anchor",
        )
        for t in (0, 1000, 7000)
    ]
    quality = build_quality_from_joint_artifacts(
        job_id="j",
        trajectory=dict(
            samples=rows,
            evaluation_window={"start_ms": 1000},
            anchor_chain={"Player_3": {"verified_start_ms": 1000}},
        ),
        runtime_diagnostics={"processed_tick_timestamps_ms": [0, 1000, 2000, 6000, 7000]},
        roster={"players": [{"global_player_id": "g", "player_id": "Player_3"}]},
    )
    assert not quality.hard_invariants["unverified_counted_zero"]
    assert quality.players["Player_3"].longest_gap_seconds == 6
    assert quality.full_window_reference["Player_3"]["canonical_ticks"] == 2


def test_legacy_quality_has_no_minimum_duration():
    d = build_quality_from_joint_artifacts(
        job_id="old", trajectory=dict(samples=[sample(100, 2, 2)]), roster={}
    )
    assert d.status == "available" and d.attempted_ticks == 1
    assert "unverified_counted_zero" not in d.hard_invariants


def test_stereo_has_priority_after_merge():
    from app.vision.multiview.roster_hits import attribute

    e = dict(
        event_id="h", event_type="hit", timestamp_sec=0.1, image_xy=[500, 500], diagnostics={"view_id": "b"}
    )
    seg = dict(
        start_event_id="h",
        metric_validity="metric_multiview",
        samples=[
            dict(timestamp_sec=0.1, court_xy=[4, 6], validity="approximate_multiview", source="detected")
        ],
    )
    rows = [dict(sample(100, 2, 2), identity_verified=True)]
    attribute(dict(events=[e], segments=[seg]), rows, [entry()])
    assert e["attribution"]["method"] == "roster_stereo"
    assert e["hitter_player_id"] == seg["hitter_player_id"] == "Player_3"
    # An approximate camera model cannot place the ball well enough to decide.
    seg.update(metric_validity="approximate_multiview")
    seg["samples"][0]["court_xy"] = [4, 17]
    e["image_xy"] = [20, 45]
    attribute(dict(events=[e], segments=[seg]), rows, [entry()])
    assert e["attribution"]["method"] == "roster_bbox"
    assert e["hitter_player_id"] == "Player_3"


@pytest.mark.parametrize(
    "other,provenance,confirmed",
    [([20, 45], "detected", True), ([400, 45], "detected", False), ([400, 45], "interpolated", True)],
)
def test_ball_must_touch_the_player_in_both_cameras(other, provenance, confirmed):
    from app.vision.multiview.roster_hits import attribute

    hit = dict(
        event_id="h", event_type="hit", timestamp_sec=0.1, image_xy=[20, 45], diagnostics={"view_id": "a"}
    )
    path = [dict(timestamp_sec=0.1, image_xy=other, provenance=provenance)]
    seg = dict(start_event_id="h", image_paths_by_view={"b": path})
    attribute(dict(events=[hit], segments=[seg]), [dict(sample(100, 2, 2), identity_verified=True)], [entry()])
    assert (hit["ownership_status"] == "confirmed") is confirmed
    assert len(hit["diagnostics"]["contact_evidence"]["views"]) == (2 if provenance == "detected" else 1)


def test_one_contact_is_one_hit():
    from app.vision.multiview.roster_hits import attribute

    times = [0.1, 0.3, 0.9]
    hits = [
        dict(event_id=str(t), event_type="hit", timestamp_sec=t, image_xy=[x, 45], diagnostics={"view_id": "a"})
        for t, x in zip(times, [48, 20, 20])
    ]
    segs = [dict(start_event_id=str(t)) for t in times]
    rows = [dict(sample(t * 1000, 2, 2), identity_verified=True) for t in times]
    attribute(dict(events=hits, segments=segs), rows, [entry()])
    assert [h["hitter_player_id"] for h in hits] == [None, "Player_3", "Player_3"]
    assert hits[0]["diagnostics"]["ownership_reason"] == "same_contact"
    assert segs[0]["ownership_status"] == "unassigned" and segs[0]["hitter_player_id"] is None


def test_f1_preserves_raw_provenance():
    from app.vision.multiview.offline_refinement import (
        F0TickViewState,
        F0TickSnapshot,
        F0RefinementSnapshot,
        refusion_frozen_snapshot,
    )

    state = F0TickViewState(True, 0.95, (4, 5), "base", 1, 100.0, 100.0)
    snapshot = F0RefinementSnapshot(
        global_player_ids=("g",),
        view_ids=("cam_1", "cam_2"),
        ticks=(F0TickSnapshot(1, 100, 1, observations=(("g", "cam_1", state),)),),
    )
    from app.vision.multiview.joint_artifact import FusedSample

    orig = FusedSample(
        "g", 100, 1, 4, 5, "single_view_fallback", True, view_observations={"cam_1": {"source_track_id": 9}}
    )
    result = refusion_frozen_snapshot(snapshot=snapshot, recovered=[], f0_samples=[orig])
    assert result.samples[0].view_observations["cam_1"]["source_track_id"] == 9


def test_opposite_view_unbound_competition_and_seed_missing():
    from app.vision.multiview.anchor_chain import verify

    rows = [sample(0, 1, 1), sample(100, 2, 2)]
    for s in rows:
        s["contributing_views"] = ["a"]
    frames = {
        0: {"a": {"1": [4, 5, None]}, "b": {"9": [4, 5, None], "10": [5, 5, None]}},
        100: {"a": {"2": [4, 5, None]}},
    }
    assert verify(rows, [entry()], frames)["Player_3"]["verified_start_ms"] == 100
    assert verify(rows, [entry()], {})["Player_3"]["fallback_reason"] == "missing_evidence"


def test_conflicting_recovery_is_not_fused():
    from app.vision.multiview.anchor_chain import verify

    rows = [sample(0, 1, 1), sample(100, 2, 1)]
    bad = rows[0]["view_observations"]["a"]
    bad.update(observation_origin="offline_refinement", source_track_id=None, tracklet_lineage_id=None)
    frames = {0: {"b": {"1": [4, 5, None]}}, 100: {"a": {"2": [4, 5, None]}, "b": {"1": [4, 5, None]}}}
    report = verify(rows, [entry()], frames)["Player_3"]
    assert report["excluded_views"] == 1
    assert rows[0]["contributing_views"] == ["b"]


def test_v3_segment_local_clock_and_half_conflict():
    from app.vision.multiview.roster_hits import attribute

    hit = dict(event_id="h", event_type="hit", timestamp_sec=10, diagnostics={"view_id": "b"})
    seg = dict(
        segment_id="s",
        start_event_id="h",
        samples=[dict(timestamp_sec=0, court_xy=[4, 21.9], validity="valid", source="detected")],
    )
    b = dict(
        schema_version="reconstructed_ball_trajectory.v3",
        coordinate_semantics={"validity": "metric_multiview"},
        events=[hit],
        segments=[seg],
        diagnostics={"segment_windows": [dict(segment_id="s", start_sec=10)]},
    )
    row = dict(sample(10000, 2, 2), identity_verified=True, y_ft=23)
    attribute(b, [row], [entry()])
    assert hit["diagnostics"]["ownership_reason"] == "half_conflict"
    row["y_ft"] = 20
    attribute(b, [row], [entry()])
    assert hit["hitter_player_id"] == "Player_3"


def test_resolved_plan_keeps_authority_and_immutable_warnings():
    plan = (
        [dict(start_ms=100, end_ms=500, ordinal=1, source="formal_segmentation_plan")],
        [],
        "formal_segmentation_plan",
    )
    result = events.build_shot_rally_events(
        job_id="j",
        video_id=None,
        match_format="doubles",
        reconstructed_payload={"status": "available"},
        resolved_boundaries=plan,
    )
    assert result.provenance["rally_authority"] == "formal_segmentation_plan"
    assert plan[1] == []


def test_overlay_uses_verified_start_before_rally():
    from app.vision.multiview.fused_overlay_builder import FusedPlayerOverlayBuilder
    from app.vision.multiview.fused_overlay_bundle import JointOverlayEvidenceBundle

    b = JointOverlayEvidenceBundle(
        reference_view_id="cam_1",
        identity_start_ms_by_global={"g": 100},
        fused_samples={
            "g": {
                2: {"identity_verified": True},
                # A short predicted gap after the anchor keeps its own display rules.
                3: {"identity_verified": False, "identity_status": "predicted"},
                4: {"identity_verified": True, "excluded_identity_views": ["cam_1"]},
            }
        },
    )
    assert not FusedPlayerOverlayBuilder._identity_visible(b, "g", 1, 99)
    assert FusedPlayerOverlayBuilder._identity_visible(b, "g", 2, 100)
    assert FusedPlayerOverlayBuilder._identity_visible(b, "g", 3, 150)
    assert not FusedPlayerOverlayBuilder._identity_visible(b, "g", 4, 200)
