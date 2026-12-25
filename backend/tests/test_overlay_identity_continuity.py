from app.vision.multiview.fused_overlay_types import (
    FusedAnonymousOverlayObservation,
    FusedPlayerOverlayFrame,
    FusedPlayerOverlayPlayer,
)
from app.vision.multiview.overlay_identity_continuity import link_identity_gaps


def _box(x, bottom=500.0, height=200.0):
    return [x - height / 5, bottom - height, x + height / 5, bottom]


def _player(number, box, evidence="base_observed", **extra):
    return FusedPlayerOverlayPlayer(
        player_id=f"Player_{number}",
        label=f"P{number}",
        bbox=box,
        footpoint=[(box[0] + box[2]) / 2, box[3]],
        evidence_type=evidence,
        source_confidence=0.8,
        **extra,
    )


def _anonymous(box, name="a", confidence=0.7):
    return FusedAnonymousOverlayObservation(observation_id=name, bbox=box, source_confidence=confidence)


def _frames(rows):
    """rows: (players, anonymous)，30 帧/秒。"""
    return [
        FusedPlayerOverlayFrame(
            frame_index=i, timestamp_seconds=i / 30, players=players, anonymous_observations=anonymous
        )
        for i, (players, anonymous) in enumerate(rows)
    ]


def _find(frame, number):
    return next((p for p in frame.players if p.player_id == f"Player_{number}"), None)


def test_flicker_between_named_and_anonymous_becomes_one_named_box():
    frames = _frames([
        ([_player(1, _box(300 + i))], []) if i % 2 == 0 else ([], [_anonymous(_box(300 + i))])
        for i in range(21)
    ])
    counts = link_identity_gaps(frames)
    assert counts["continuity_detection"] == 10
    assert all(_find(f, 1) and not f.anonymous_observations for f in frames)
    linked = _find(frames[1], 1)
    assert linked.bbox == _box(301)
    assert linked.evidence_type == "continuity_linked"
    assert linked.bbox_source == "continuity_detection"


def test_short_gap_without_detection_is_interpolated():
    frames = _frames([([_player(1, _box(300 + 2 * i))] if i in (0, 10) else [], []) for i in range(11)])
    link_identity_gaps(frames)
    middle = _find(frames[5], 1)
    assert middle.bbox == _box(310)
    assert middle.bbox_source == "continuity_interpolated"


def test_long_gap_without_detection_stays_open():
    frames = _frames([([_player(1, _box(300))] if i in (0, 60) else [], []) for i in range(61)])
    link_identity_gaps(frames)
    assert all(_find(f, 1) is None for f in frames[1:60])


def test_long_gap_follows_a_continuous_detection():
    frames = _frames([
        ([_player(1, _box(300 + 3 * i))], []) if i in (0, 60) else ([], [_anonymous(_box(300 + 3 * i))])
        for i in range(61)
    ])
    link_identity_gaps(frames)
    assert all(_find(f, 1).bbox == _box(300 + 3 * i) for i, f in enumerate(frames))


def test_jump_between_the_two_ends_is_not_bridged():
    frames = _frames([
        ([_player(1, _box(300))], []),
        ([], []),
        ([_player(1, _box(900))], []),
    ])
    link_identity_gaps(frames)
    assert _find(frames[1], 1) is None


def test_crossing_players_do_not_take_each_others_detection():
    """两人都没认出且靠在一起时，单个检测框分不清是谁的，只能插值，不能拿来当某个人。"""
    rows = []
    for i in range(11):
        one, two = _box(300 + 4 * i), _box(340 - 4 * i)
        if i in (0, 10):
            rows.append(([_player(1, one), _player(2, two)], []))
        else:
            rows.append(([], [_anonymous(_box(320))]))
    frames = _frames(rows)
    counts = link_identity_gaps(frames)
    assert "continuity_detection" not in counts
    assert _find(frames[2], 1).bbox == _box(308)
    assert _find(frames[8], 2).bbox == _box(308)


def test_detection_beside_a_player_seen_by_the_other_camera_is_not_taken():
    ghost = _player(2, _box(305), "cross_view_projected", donor_view="cam_2", display_state="PROJECTED_POINT")
    ghost.bbox = None
    frames = _frames([
        ([_player(1, _box(300))], []),
        ([ghost], [_anonymous(_box(304))]),
        ([_player(1, _box(300))], []),
    ])
    link_identity_gaps(frames)
    assert _find(frames[1], 1).bbox == _box(300)
    assert _find(frames[1], 1).bbox_source == "continuity_interpolated"


def test_detection_on_an_already_named_player_is_not_reused():
    frames = _frames([
        ([_player(1, _box(300)), _player(2, _box(330))], []),
        ([_player(2, _box(310))], [_anonymous(_box(308))]),
        ([_player(1, _box(300)), _player(2, _box(290))], []),
    ])
    link_identity_gaps(frames)
    assert _find(frames[1], 1).bbox_source == "continuity_interpolated"
    assert _find(frames[1], 2).evidence_type == "base_observed"
    assert not frames[1].anonymous_observations


def test_brief_half_body_box_is_replaced():
    frames = _frames([([_player(1, _box(300) if i != 2 else _box(300, 420, 90))], []) for i in range(5)])
    link_identity_gaps(frames)
    assert _find(frames[2], 1).bbox == _box(300)
    assert _find(frames[2], 1).evidence_type == "continuity_linked"


def test_unknown_person_is_kept_but_blips_are_hidden():
    frames = _frames([
        ([_player(1, _box(300))], [_anonymous(_box(900), "lasting"), *([_anonymous(_box(1500), "blip")] if i < 3 else [])])
        for i in range(30)
    ])
    link_identity_gaps(frames)
    assert all([a.observation_id for a in f.anonymous_observations] == ["lasting"] for f in frames)


def test_extra_box_is_hidden_when_everyone_is_named():
    frames = _frames([
        ([_player(n, _box(300 * n)) for n in range(1, 5)], [_anonymous(_box(1700))]) for _ in range(30)
    ])
    link_identity_gaps(frames, expected_player_count=4)
    assert not any(f.anonymous_observations for f in frames)
