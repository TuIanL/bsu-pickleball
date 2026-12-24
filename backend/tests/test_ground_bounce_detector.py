"""双机位落地判定：落地、击球、最高点三种折点要分得开。"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from app.vision.multiview.ball_stereo.canonical_runner import CanonicalBallStereoProcessor
from app.vision.multiview.ball_stereo.ground_bounce_detector import CourtScale, GroundBounceDetector
from app.vision.pickleball_game_analysis.schemas import TrajectoryPoint

# 2026-07-20 双摄标定（图像 → 本机位球场坐标）
HOMOGRAPHIES = {
    "cam_1": [
        [0.07349656, 0.05130892, -63.56204388],
        [-0.00973139, 0.33897683, -41.02917111],
        [-0.00017873, 0.00502127, 1.0],
    ],
    "cam_2": [
        [0.06407017, 0.04518348, -51.85255758],
        [-0.00946009, 0.28821729, -38.05161904],
        [-0.000215, 0.00439205, 1.0],
    ],
}
FPS = 30.0


def _track(kink_sec, xy, before, after, *, start=0.0, stop=1.0, drop=()):
    """在 kink_sec 处换速度的直线轨迹，速度单位为像素/秒。"""
    points = []
    for tick in range(round(start * FPS), round(stop * FPS) + 1):
        t = tick / FPS
        velocity = before if t < kink_sec else after
        position = tuple(float(xy[i] + velocity[i] * (t - kink_sec)) for i in (0, 1))
        points.append(
            TrajectoryPoint(
                frame_index=tick,
                timestamp_sec=t,
                image_xy=None if tick in drop else position,
                court_xy=None,
                confidence=0.8,
                source="detected",
            )
        )
    return points


# 数值取自真实片段：55.17 秒落地、53.10 秒近端击球、98.53 秒发球
FAR_BOUNCE = _track(0.5, (1040, 161), (141, 211), (76, -230))
NEAR_BOUNCE = _track(0.5, (720, 699), (-620, 1649), (-525, 296))
NEAR_HIT = _track(0.5, (688, 700), (351, 283), (940, -2011), stop=0.8)
FAR_SERVE = _track(0.5, (1074, 134), (-43, 181), (-88, -169))
NEAR_SERVE = _track(0.5, (568, 649), (200, 396), (1079, -2200), stop=0.75)


def _detect(cam_1, cam_2):
    return GroundBounceDetector().detect({"cam_1": cam_1, "cam_2": cam_2}, HOMOGRAPHIES)


def test_two_views_of_one_landing_become_one_bounce_from_the_closer_camera():
    (bounce,) = _detect(FAR_BOUNCE, NEAR_BOUNCE)

    assert bounce.timestamp_sec == pytest.approx(0.5, abs=0.02)
    assert bounce.view_id == "cam_2"
    assert set(bounce.image_xy_by_view) == {"cam_1", "cam_2"}


def test_landing_seen_by_only_one_camera_is_kept():
    (bounce,) = _detect([], NEAR_BOUNCE)

    assert bounce.view_id == "cam_2"
    assert set(bounce.image_xy_by_view) == {"cam_2"}


def test_landing_shortly_before_a_hit_is_found():
    # 反弹后只剩 3 帧就被打走，旧规则要求 20 帧连续轨迹，一定会漏
    (bounce,) = _detect([], _track(0.5, (720, 699), (-620, 1649), (-525, 296), stop=0.6))

    assert bounce.timestamp_sec == pytest.approx(0.5, abs=0.02)


def test_hit_is_not_a_landing():
    assert _detect([], NEAR_HIT) == []


def test_hit_seen_by_the_near_camera_overrules_a_landing_like_far_view():
    assert len(_detect(FAR_SERVE, [])) == 1
    near = {"cam_1": NEAR_SERVE, "cam_2": FAR_SERVE}

    assert GroundBounceDetector().detect(near, HOMOGRAPHIES) == []


def test_top_of_an_arc_is_not_a_landing():
    points = _track(0.5, (900, 120), (60, 0), (60, 0))
    arc = [
        TrajectoryPoint(p.frame_index, p.timestamp_sec, (p.image_xy[0], 120 + 600 * (p.timestamp_sec - 0.5) ** 2), None, 0.8, "detected")
        for p in points
    ]

    assert _detect(arc, []) == []


def test_long_gap_around_the_landing_reports_nothing():
    assert _detect([], _track(0.5, (720, 699), (-620, 1649), (-525, 296), drop=range(12, 19))) == []


def test_court_scale_grows_towards_the_camera_and_rejects_degenerate_calibration():
    scale = CourtScale(HOMOGRAPHIES["cam_1"])

    assert scale(149) == pytest.approx(20.9, abs=0.3)
    assert scale(735) == pytest.approx(60.0, abs=0.5)
    with pytest.raises((ValueError, np.linalg.LinAlgError)):
        CourtScale(np.zeros((3, 3)))


def _processor(homographies):
    processor = CanonicalBallStereoProcessor(
        job_id="job",
        take_id="take",
        reference_view_id="cam_1",
        secondary_view_id="cam_2",
        detectors={},
        trackers={},
        projections={},
        source_fps=60.0,
        frame_stride=2,
    )
    processor.trajectory_points_by_view = {"cam_1": FAR_BOUNCE, "cam_2": NEAR_BOUNCE}
    processor.runtimes = {
        view_id: SimpleNamespace(
            homography=homographies.get(view_id),
            view_input=SimpleNamespace(court_orientation="identity" if view_id == "cam_1" else "rotate_180"),
        )
        for view_id in ("cam_1", "cam_2")
    }
    return processor


def test_processor_publishes_one_bounce_at_the_average_court_position_and_no_hit():
    events, diagnostics = _processor(HOMOGRAPHIES)._resolve_events()

    (event,) = events
    assert event.event_type.value == "bounce"
    assert event.diagnostics["court_coordinate_source"] == "dual_view_ground_average"
    assert event.court_xy == pytest.approx((13.2, 3.2), abs=0.4)
    assert diagnostics["bounce_method"] == "dual_view_velocity_kink.v1"


def test_processor_keeps_the_old_rule_when_a_camera_has_no_calibration():
    _, diagnostics = _processor({"cam_1": HOMOGRAPHIES["cam_1"]})._resolve_events()

    assert diagnostics["bounce_method"] == "trajectory_lag20"
