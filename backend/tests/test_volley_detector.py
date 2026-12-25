"""截击判定：球没落地就被打回去；说不清时不下结论。"""

from __future__ import annotations

import numpy as np
import pytest
from test_contact_turn_detector import FPS, PROJECTIONS, _path, _processor, _views

from app.services import canonical_shot_rally_events as composer
from app.vision.multiview.ball_stereo.contact_turn_detector import ContactTurnDetector
from app.vision.multiview.ball_stereo.volley_detector import VolleyDetector, height_sign
from app.vision.pickleball_game_analysis.reconstruction_schemas import event_to_payload


def _rally(*shots):
    """按自由落体生成飞行。``shots`` 为 ``(秒, 长边位置, 触拍高度, 中途落地的秒数或 None)``。"""
    path = {}
    for (start, y0, z0, _), (end, y1, z1, bounce) in zip(shots, shots[1:], strict=False):
        legs = [(start, z0, end, z1)] if bounce is None else [(start, z0, bounce, 0.0), (bounce, 0.0, end, z1)]
        for leg_start, low, leg_end, high in legs:
            for tick in range(round(leg_start * FPS), round(leg_end * FPS) + 1):
                t = tick / FPS
                line = low + (high - low) * (t - leg_start) / (leg_end - leg_start)
                height = line + 16.1 * (t - leg_start) * (leg_end - t)
                path[tick] = (8.0, y0 + (y1 - y0) * (t - start) / (end - start), height)
    return path


# 前三拍都先落地再打，落地高度用来检查标定；第四拍才是要判断的那一拍
WARMUP = [(0, 4, 3, None), (1.2, 40, 3, 0.8), (2.4, 4, 3, 2.0), (3.6, 40, 3, 3.2)]
BOUNCES = [0.8, 2.0, 3.2]


def _call(last, *, bounces=BOUNCES, hidden=(), projections=PROJECTIONS):
    path = _rally(*WARMUP, last, (last[0] + 0.6, 40, 5, None))
    drop = [tick for tick in path if any(a < tick / FPS < b for a, b in hidden)]
    detector = ContactTurnDetector()
    track = detector.track(_views(path, drop=drop), PROJECTIONS)
    contacts = detector.contacts(track)
    calls = VolleyDetector().classify(track, contacts, bounces, projections)
    assert len(calls) == len(contacts)
    index = min(range(len(contacts)), key=lambda i: abs(contacts[i].timestamp_sec - last[0]))
    assert contacts[index].timestamp_sec == pytest.approx(last[0], abs=0.05)
    return calls[index]


def test_ball_hit_before_it_lands_is_a_volley():
    call = _call((4.2, 14, 4, None))

    assert call.is_volley is True
    assert call.min_height_ft >= 1


def test_ball_that_landed_first_is_not_a_volley():
    call = _call((4.8, 4, 3, 4.4), bounces=[*BOUNCES, 4.4])

    assert (call.is_volley, call.reason) == (False, "bounced")


def test_missed_landing_does_not_become_a_volley():
    call = _call((4.8, 4, 3, 4.4))

    assert (call.is_volley, call.reason) == (None, "ball_near_ground")


def test_half_volley_is_left_undecided():
    # 落地后一两帧就被打起来
    call = _call((4.5, 8, 0.8, 4.43))

    assert (call.is_volley, call.reason) == (None, "ball_near_ground")


def test_landing_hidden_from_the_cameras_is_left_undecided():
    call = _call((4.8, 4, 3, 4.4), hidden=[(4.25, 4.62)])

    assert (call.is_volley, call.reason) == (None, "ball_unseen")


def test_short_hidden_stretch_is_bridged_by_the_flight():
    assert _call((4.3, 12, 5, None), hidden=[(4.0, 4.24)]).is_volley is True


def test_bad_calibration_gives_no_answer():
    # 用不在落地时刻的时间冒充落地，等于标定算出的落地高度不为零
    call = _call((4.2, 14, 4, None), bounces=[0.4, 1.6, 2.8])

    assert (call.is_volley, call.reason) == (None, "height_unreliable")


def test_ball_that_never_crossed_the_net_gives_no_answer():
    call = _call((4.2, 25, 4, None))

    assert (call.is_volley, call.reason) == (None, "same_side")


def test_height_direction_follows_the_cameras():
    flipped = {view: matrix @ np.diag([1, 1, -1, 1]) for view, matrix in PROJECTIONS.items()}

    assert height_sign(PROJECTIONS) == 1
    assert height_sign(flipped) == -1
    assert height_sign({**PROJECTIONS, "cam_2": flipped["cam_2"]}) is None


def test_processor_passes_the_volley_on_to_the_shot(monkeypatch):
    from app.vision.pickleball_game_analysis.schemas import BounceEvent

    processor = _processor(_rally(*WARMUP, (4.2, 14, 4, None), (4.8, 40, 5, None)))
    landings = [
        BounceEvent(
            event_id=f"bounce-{i}",
            frame_index=round(second * FPS),
            timestamp_sec=second,
            image_xy=(0.0, 0.0),
            court_xy=(8.0, 20.0),
            confidence=0.9,
            detection_method="test",
            diagnostics={"refined_timestamp_sec": second},
        )
        for i, second in enumerate(BOUNCES)
    ]
    monkeypatch.setattr(processor, "_detect_ground_bounces", lambda: {"cam_1": landings, "cam_2": []})

    events, _ = processor._resolve_events()
    payloads = {event.event_id: event_to_payload(event) for event in events}
    hit = next(e for e in payloads.values() if e["event_type"] == "hit" and abs(e["timestamp_sec"] - 4.2) < 0.05)

    shot = composer._build_shot(
        "shot-001", [{"segment_id": "s", "start_event_id": hit["event_id"], "samples": []}], payloads, [], [], "doubles"
    )

    assert shot.is_volley is True
    assert shot.provenance["volley_detection"]["method"] == "dual_view_height.v1"
    assert shot.provenance["volley_detection"]["reason"] == "ball_stayed_up"


def test_processor_without_two_camera_landings_says_nothing():
    events, _ = _processor(_path((0, 14, 4), (0.7, 32, 0), (1.0, 40, 3), (1.6, 15, 6)))._resolve_events()

    (hit,) = [event for event in events if event.event_type.value == "hit"]
    assert "volley" not in hit.diagnostics
