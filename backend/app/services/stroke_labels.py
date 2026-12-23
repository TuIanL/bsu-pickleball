"""Optional, per-contact classification on the canonical timeline."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from statistics import median
from time import perf_counter

import numpy as np

from app.vision.stroke_classification.side_model import extract_side_features, load_side_model

KEY = "stroke_classification"
# 反手在真实素材上错误偏多，暂不写入结论，只保留概率；改进并验收后把 "backhand" 加回来。
RELEASED = frozenset({"forehand"})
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


def select_view(shot: dict, views: dict) -> tuple[str | None, float, list[Sample]]:
    best = None, 0.0, []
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
            if height > best[1]:
                best = view_id, height, sorted(samples, key=lambda s: s.time)
    return best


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
        }
        try:
            if model is None:
                model = model_loader()
            info["model_version"] = model.model_version
            view, height, samples = select_view(shot, views)
            info.update(view_id=view, bbox_height_px=height or None, frame_count=len(samples))
            if not view:
                info["reason"] = "no_observed_view"
            elif height < 150:
                info["reason"] = "player_too_small"
            elif len(samples) < 12:
                info["reason"] = "insufficient_frames"
            else:
                if infer is None:
                    try:
                        infer = runtime(settings)
                    except Exception:
                        skipped = deepcopy(events)
                        skipped.setdefault("provenance", {})[KEY] = {"reason": "pose_runtime_unavailable"}
                        return skipped
                points, times = [], []
                info["frame_count"] = 0
                for sample, frame in reader(paths[view], samples):
                    joints = infer(frame, sample.bbox)
                    if len(joints) == 26:
                        points.append(joints)
                        times.append(sample.time)
                        info["frame_count"] += 1
                if len(points) < 12:
                    info["reason"] = "insufficient_frames"
                else:
                    features = extract_side_features(np.asarray(points), np.asarray(times))
                    p = model.backhand_probability(features)
                    if not 0 <= p <= 1:
                        raise ValueError("Invalid probability")
                    info["backhand_probability"] = p
                    side = "backhand" if p >= 0.5 else "forehand"
                    if max(p, 1 - p) < 0.7:
                        info["reason"] = "low_confidence"
                    elif side not in RELEASED:
                        info["reason"] = "backhand_not_released"
                    else:
                        shot["stroke_type"] = side
                        info["status"] = "classified"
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
