"""双机位击球判定：只有让球在场地长边方向掉头的才是击球。"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from app.vision.multiview.ball_stereo.canonical_runner import CanonicalBallStereoProcessor
from app.vision.multiview.ball_stereo.contact_turn_detector import ContactTurnDetector
from app.vision.multiview.roster_hits import attribute
from app.vision.pickleball_game_analysis.schemas import TrajectoryPoint

FPS = 30.0


def _camera(center, target):
    """架在底线后方的相机，单位英尺。"""
    forward = np.subtract(target, center) / np.linalg.norm(np.subtract(target, center))
    right = np.cross(forward, (0, 0, 1))
    right /= np.linalg.norm(right)
    rotation = np.vstack([right, np.cross(forward, right), forward])
    intrinsics = np.array([[1400, 0, 960], [0, 1400, 540], [0, 0, 1]], dtype=float)
    return intrinsics @ np.column_stack([rotation, -rotation @ np.asarray(center, dtype=float)])


PROJECTIONS = {
    "cam_1": _camera((10, 62, 14), (10, 22, 0)),
    "cam_2": _camera((10, -18, 14), (10, 22, 0)),
}


def _path(*knots):
    """``(秒, 长边位置, 高度)`` 折线，中间每一帧线性插值；横向位置固定在 8 英尺。"""
    seconds, y, z = np.array(knots, dtype=float).T
    ticks = np.arange(round(seconds[0] * FPS), round(seconds[-1] * FPS) + 1)
    times = ticks / FPS
    return {int(k): (8.0, np.interp(t, seconds, y), np.interp(t, seconds, z)) for k, t in zip(ticks, times, strict=True)}


def _views(path, *, drop=(), moved=None):
    views = {}
    for view_id, projection in PROJECTIONS.items():
        points = []
        for tick, position in path.items():
            pixel = projection @ np.append((moved or {}).get(tick, position), 1.0)
            points.append(
                TrajectoryPoint(
                    frame_index=tick,
                    timestamp_sec=tick / FPS,
                    image_xy=None if tick in drop else tuple((pixel[:2] / pixel[2]).tolist()),
                    court_xy=None,
                    confidence=0.8,
                    source="detected",
                )
            )
        views[view_id] = points
    return views


def _detect(path, **kwargs):
    return ContactTurnDetector().detect(_views(path, **kwargs), PROJECTIONS)


def _times(contacts):
    return [contact.timestamp_sec for contact in contacts]


# 从网前飞来，中途落地，在另一侧底线被打回
RETURN = _path((0, 14, 4), (0.7, 32, 0), (1.0, 40, 3), (1.6, 15, 6))


def test_the_ball_turning_around_is_one_hit():
    (contact,) = _detect(RETURN)

    assert contact.kind == "turn"
    assert contact.timestamp_sec == pytest.approx(1.0, abs=0.02)
    assert contact.court_xy == pytest.approx((8.0, 40.0), abs=0.6)


def test_bounce_arc_top_and_net_crossing_are_not_hits():
    assert _detect(_path((0, 14, 3), (0.4, 24, 9), (0.9, 36, 0), (1.3, 46, 3))) == []


def test_hit_hidden_from_both_cameras_is_timed_from_the_flights_around_it():
    (contact,) = _detect(RETURN, drop=range(26, 36))

    assert contact.timestamp_sec == pytest.approx(1.0, abs=0.04)
    assert contact.unseen_sec > 0.3


def test_serve_starts_when_the_held_ball_leaves():
    (contact,) = _detect(_path((0, 45, 3), (0.8, 44.6, 3), (1.7, 8, 2)))

    assert contact.kind == "serve"
    assert contact.timestamp_sec == pytest.approx(0.8, abs=0.04)


def test_flight_first_seen_near_a_baseline_counts_as_a_serve():
    # 发球前球一直被身体挡住，第一次看到时已经在飞
    (contact,) = _detect(_path((0, 4, 4), (1.0, 40, 3)))

    assert contact.kind == "serve"
    assert contact.timestamp_sec == pytest.approx(0.0, abs=0.04)


def test_ball_dropping_off_the_net_is_not_a_hit():
    assert _detect(_path((0, 11, 4), (0.4, 21, 2), (1.1, 16, 0))) == []


def test_ball_coming_back_from_the_fence_is_not_a_hit():
    assert _detect(_path((0, 30, 4), (0.8, 60, 2), (1.6, 48, 1))) == []


def test_a_few_misdetections_do_not_create_hits():
    straight = _path((0, 14, 4), (1.2, 46, 3))

    assert _detect(straight, moved={15: (8, 14, 4), 16: (8, 14, 4)}) == []


def test_two_quick_volleys_are_both_kept():
    contacts = _detect(_path((0, 12, 4), (0.5, 30, 3), (0.9, 16, 3), (1.4, 34, 3)))

    assert _times(contacts) == pytest.approx([0.5, 0.9], abs=0.03)


def test_cameras_that_do_not_agree_are_not_used():
    views = _views(RETURN)
    # 第二个机位的标定与画面差了一百多像素
    shifted = np.array([[1, 0, 0], [0, 1, 160], [0, 0, 1]]) @ PROJECTIONS["cam_2"]

    assert ContactTurnDetector().detect(views, {**PROJECTIONS, "cam_2": shifted}) is None


def test_too_few_shared_points_are_not_used():
    assert _detect(_path((0, 2, 4), (0.1, 6, 4))) is None


def _processor(path, *, contact_projections=PROJECTIONS, projections=None, **kwargs):
    processor = CanonicalBallStereoProcessor(
        job_id="job",
        take_id="take",
        reference_view_id="cam_1",
        secondary_view_id="cam_2",
        detectors={},
        trackers={},
        projections=projections or {},
        contact_projections=contact_projections,
        source_fps=60.0,
        frame_stride=2,
    )
    processor.trajectory_points_by_view = _views(path, **kwargs)
    processor.contact_points_by_view = _views(path, **kwargs)
    processor.runtimes = {view_id: SimpleNamespace(homography=None) for view_id in PROJECTIONS}
    return processor


def test_processor_publishes_one_hit_from_the_camera_next_to_the_player():
    events, diagnostics = _processor(RETURN)._resolve_events()

    (hit,) = [event for event in events if event.event_type.value == "hit"]
    assert diagnostics["hit_method"] == "dual_view_court_turn.v1"
    assert hit.frame_index == 30
    assert hit.diagnostics["view_id"] == "cam_1"
    assert hit.image_xy == pytest.approx(_views(RETURN)["cam_1"][30].image_xy)
    assert set(hit.diagnostics["image_xy_by_view"]) == {"cam_1", "cam_2"}
    # 球在空中，不能把它当成落在地面上的点
    assert hit.court_xy is None


def test_processor_uses_the_contact_cameras_even_when_the_reconstruction_cameras_are_off():
    turned = {view_id: projection[:, [1, 0, 2, 3]] for view_id, projection in PROJECTIONS.items()}

    events, diagnostics = _processor(RETURN, projections=turned)._resolve_events()

    assert diagnostics["hit_method"] == "dual_view_court_turn.v1"
    assert sum(event.event_type.value == "hit" for event in events) == 1


def test_processor_keeps_the_old_rule_without_usable_cameras():
    _, diagnostics = _processor(RETURN, contact_projections={"cam_1": PROJECTIONS["cam_1"]})._resolve_events()

    assert diagnostics["hit_method"] == "single_view_velocity_change"


def test_processor_keeps_unconfirmed_ball_positions_for_contacts_only():
    processor = _processor(RETURN)
    processor.contact_points_by_view = {"cam_1": [], "cam_2": []}
    processor.trajectory_points_by_view = {"cam_1": [], "cam_2": []}
    sample = SimpleNamespace(
        accepted=True, publication_eligible=False, image_xy=(100, 200), court_xy=None, confidence=0.5, source="detected"
    )

    processor._append_canonical_trajectory_points(
        3, SimpleNamespace(take_timestamp_ms=100.0, views={}), {"cam_1": sample}
    )

    assert processor.contact_points_by_view["cam_1"][0].image_xy == (100.0, 200.0)
    assert processor.contact_points_by_view["cam_2"][0].image_xy is None
    assert processor.trajectory_points_by_view["cam_1"][0].image_xy is None


def test_hitter_missing_from_one_camera_is_found_through_the_other():
    entry = {
        "global_player_id": "g",
        "canonical_player_id": "Player_3",
        "formal_canonical_player_id": "Player_3",
        "confirmed": True,
        "anchor_timestamp_ms": 100,
        "source_view_id": "b",
        "tracklet_lineage_id": "b:track:1",
    }
    sample = {
        "take_timestamp_ms": 100,
        "global_player_id": "g",
        "identity_verified": True,
        "contributing_views": ["b"],
        "view_observations": {"b": {"bbox": [10, 10, 40, 90], "source_track_id": 1}},
    }
    hit = {
        "event_id": "h",
        "event_type": "hit",
        "timestamp_sec": 0.1,
        "image_xy": [500, 500],
        "diagnostics": {"view_id": "a", "image_xy_by_view": {"a": [500, 500], "b": [20, 45]}},
    }

    attribute({"events": [hit]}, [sample], [entry])

    assert hit["hitter_player_id"] == "Player_3"
