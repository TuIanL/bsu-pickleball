"""Optional, per-contact classification on the canonical timeline."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from math import exp, isfinite, log
from statistics import median
from time import perf_counter

import numpy as np

from app.vision.stroke_classification.side_model import (
    extract_side_features,
    faces_camera,
    load_side_model,
    mirror_horizontally,
)

KEY = "stroke_classification"
MIN_FRAMES = 12
MIN_HEIGHT_PX = 150
# 对面相机里的人天然更小；离线验证用到的最小人体框约 80 px。
MIN_OPPOSITE_HEIGHT_PX = 80
THRESHOLD = 0.7
OBSERVED = {"base_observed", "guided_observed", "refined_observed"}


@dataclass(frozen=True)
class Sample:
    time: float
    index: int
    bbox: tuple[float, ...]


def eligible(shot: dict) -> bool:
    return bool(
        shot.get("ownership_status") == "confirmed"
        and shot.get("hitter_player_id")
        and shot.get("rally_id")
        and shot.get("contact_ms") is not None
        and shot.get("stage") != "serve"
    )


def rank_views(shot: dict, views: dict) -> list[tuple[str, float, list[Sample]]]:
    """Views that observed the hitter around contact, largest player first."""
    ranked = []
    for view_id, view in views.items():
        samples = []
        for row in view.get("frames", []):
            t, index = row.get("timestamp_seconds"), row.get("source_frame_index")
            if t is None or not -600 <= t * 1000 - shot["contact_ms"] <= 400:
                continue
            if type(index) is not int or index < 0:
                continue
            matches = [p for p in row.get("players", []) if p.get("player_id") == shot["hitter_player_id"]]
            if len(matches) != 1:
                continue
            player = matches[0]
            box = player.get("bbox")
            if (
                player.get("evidence_type") not in OBSERVED
                or player.get("bbox_stale")
                or player.get("bbox_source") == "view_scale_profiled"
                or not box
                or len(box) != 4
            ):
                continue
            if all(map(isfinite, box)) and box[2] > box[0] and box[3] > box[1]:
                samples.append(Sample(t, index, tuple(box)))
        if samples:
            height = median(s.bbox[3] - s.bbox[1] for s in samples)
            ranked.append((view_id, height, sorted(samples, key=lambda s: s.time)))
    return sorted(ranked, key=lambda item: -item[1])


def combine(near: float, opposite: float) -> float:
    """两台相机各自的反手概率在对数几率上取平均：一方很确定而另一方不反对时才会显示。"""

    def logit(p: float) -> float:
        p = min(max(p, 1e-3), 1 - 1e-3)
        return log(p / (1 - p))

    return 1 / (1 + exp(-(logit(near) + logit(opposite)) / 2))


def read_frames(path, samples):
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        cursor = 0
        for sample in samples:
            if not 0 <= sample.index - cursor <= 16:
                if not cap.set(cv2.CAP_PROP_POS_FRAMES, sample.index):
                    raise OSError("Seek failed")
            else:
                for _ in range(sample.index - cursor):
                    if not cap.grab():
                        raise OSError("Decode failed")
            ok, frame = cap.read()
            if not ok:
                break
            cursor = sample.index + 1
            yield sample, frame
    finally:
        cap.release()


def pose_runtime(settings):
    from app.services.joint_pose_runtime import joint_pose_adapter

    adapter = joint_pose_adapter(settings)
    adapter.prepare()
    return adapter.raw_keypoints


def read_pose(reader, path, samples, infer) -> tuple[np.ndarray, np.ndarray]:
    points, times = [], []
    for sample, frame in reader(path, samples):
        joints = infer(frame, sample.bbox)
        if len(joints) == 26:
            points.append(joints)
            times.append(sample.time)
    return np.asarray(points, dtype=float), np.asarray(times, dtype=float)


def probability(model, points, times) -> float:
    p = model.backhand_probability(extract_side_features(points, times))
    if not 0 <= p <= 1:
        raise ValueError("Invalid probability")
    return p


def classify(
    events, overlay, paths, settings, *, reader=read_frames, runtime=pose_runtime, model_loader=load_side_model
):
    """Stage edits on a copy so a runtime failure cannot publish partial labels."""
    start = perf_counter()
    result = deepcopy(events)
    provenance = result.setdefault("provenance", {})
    views = (overlay or {}).get("views") or {}
    if not settings.enable_stroke_classification or len(views) < 2:
        reason = "unsupported_source" if settings.enable_stroke_classification else "disabled"
        provenance[KEY] = {"reason": reason}
        return result

    counts = Counter(classified=0, withheld=0, failed=0)
    infer = model = None
    for shot in result["shots"]:
        if not eligible(shot):
            continue
        started = perf_counter()
        shot["stroke_type"] = None
        info = {
            "status": "withheld",
            "reason": None,
            "model_version": None,
            "view_id": None,
            "bbox_height_px": None,
            "frame_count": 0,
            "backhand_probability": None,
            "near_backhand_probability": None,
            "opposite_view_id": None,
            "opposite_backhand_probability": None,
            "opposite_reason": None,
        }
        try:
            if model is None:
                model = model_loader()
            info["model_version"] = model.model_version
            ranked = rank_views(shot, views)
            view, height, samples = ranked[0] if ranked else (None, 0.0, [])
            info.update(view_id=view, bbox_height_px=height or None, frame_count=len(samples))
            if not view:
                info["reason"] = "no_observed_view"
            elif height < MIN_HEIGHT_PX:
                info["reason"] = "player_too_small"
            elif len(samples) < MIN_FRAMES:
                info["reason"] = "insufficient_frames"
            else:
                if infer is None:
                    try:
                        infer = runtime(settings)
                    except Exception:
                        skipped = deepcopy(events)
                        skipped.setdefault("provenance", {})[KEY] = {"reason": "pose_runtime_unavailable"}
                        return skipped
                points, times = read_pose(reader, paths[view], samples, infer)
                info["frame_count"] = len(points)
                if len(points) < MIN_FRAMES:
                    info["reason"] = "insufficient_frames"
                else:
                    p = probability(model, points, times)
                    info["near_backhand_probability"] = p
                    for other, other_height, other_samples in ranked[1:2]:
                        if other_height < MIN_OPPOSITE_HEIGHT_PX or len(other_samples) < MIN_FRAMES:
                            continue
                        # 对面相机只是补充：它读不出来时仍用近处相机的结果。
                        try:
                            points, times = read_pose(reader, paths[other], other_samples, infer)
                            # 两台相机装在同一侧时，另一台看到的也是背面，不能翻转。
                            if len(points) < MIN_FRAMES or not faces_camera(points):
                                continue
                            opposite = probability(model, mirror_horizontally(points), times)
                        except Exception:
                            info["opposite_reason"] = "inference_error"
                            continue
                        info.update(opposite_view_id=other, opposite_backhand_probability=opposite)
                        p = combine(p, opposite)
                    info["backhand_probability"] = p
                    if max(p, 1 - p) >= THRESHOLD:
                        shot["stroke_type"] = "backhand" if p >= THRESHOLD else "forehand"
                        info["status"] = "classified"
                    else:
                        info["reason"] = "low_confidence"
        except Exception:
            info.update(status="failed", reason="inference_error")
        info["elapsed_ms"] = round(1000 * (perf_counter() - started), 2)
        counts[info["status"]] += 1
        shot.setdefault("provenance", {})[KEY] = info
    provenance[KEY] = {**counts, "elapsed_ms": round(1000 * (perf_counter() - start), 2)}
    return result


def video_paths(inputs, uploads):
    import json

    paths = {}
    for item in inputs:
        slot = item.get("cameraSlot") or item.get("camera_slot")
        video = item.get("videoId") or item.get("video_id")
        if slot and video and "/" not in video and "\\" not in video:
            metadata = uploads / f"{video}.json"
            if metadata.is_file():
                paths[slot] = json.loads(metadata.read_text())["path"]
    return paths
