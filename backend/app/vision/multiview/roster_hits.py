"""Score merged contacts against final joint samples, never camera slots."""

from collections import defaultdict
from math import dist, hypot

from .anchor_chain import bindings


def _score(sample, view, image, xy):
    if xy is not None and sample.get("x_ft") is not None and sample.get("y_ft") is not None:
        d = dist(xy, (sample["x_ft"], sample["y_ft"]))
        side = (xy[1] - 22) * (sample["y_ft"] - 22) >= 0
        return 0.85 * max(0, 1 - d / 8) + 0.15 * side, dict(
            distance_ft=round(d, 3), same_half=side, court_xy=xy
        )
    if not image or view not in sample.get("contributing_views", []):
        return None
    o = sample["view_observations"].get(view, {})
    if not o.get("bbox") or o.get("source_track_id") is None:
        return None
    l, t, r, b = o["bbox"]
    x, y = image
    if b <= t or r <= l:
        return None
    d = hypot(max(l - x, 0, x - r), max(t - y, 0, y - b))
    return max(0, 1 - 2 * d / (b - t)), dict(
        distance_px=round(d, 2), height_px=round(b - t, 2), track_id=o["source_track_id"]
    )


def attribute(ball, samples, entries):
    audit = bindings(entries)
    ball["player_roster"] = [dict(player_id=e["canonical_player_id"]) for e in audit.values()]
    by_time = defaultdict(list)
    for s in samples:
        by_time[round(s["take_timestamp_ms"] / 100)].append(s)
    # V3 optimizer samples use a segment-local clock. Hybrid v4 uses take time.
    offsets = {}
    if ball.get("schema_version") == "reconstructed_ball_trajectory.v3":
        offsets = {
            w["segment_id"]: w["start_sec"]
            for w in (ball.get("diagnostics") or {}).get("segment_windows", [])
        }
    stereo = defaultdict(list)
    for seg in ball.get("segments", []):
        for s in seg.get("samples", []):
            if (
                s.get("court_xy")
                and s.get("validity") in {"valid", "approximate_multiview", "metric", "validated_multiview"}
                and s.get("source") not in {"model_predicted", "interpolated"}
            ):
                when = s["timestamp_sec"] + offsets.get(seg.get("segment_id"), 0)
                stereo[round(when * 10)].append((when, s["court_xy"]))
    owners = {}
    for hit in ball.get("events", []):
        if hit.get("event_type") != "hit":
            continue
        diag = hit.setdefault("diagnostics", {})
        view = diag.get("view_id")
        ts = hit["timestamp_sec"]
        tick = round(ts * 10)
        closest = {}
        for i in range(tick - 1, tick + 2):
            for s in by_time.get(i, []):
                dt = abs(s["take_timestamp_ms"] - ts * 1000)
                gid = s["global_player_id"]
                if dt <= 60 and (gid not in closest or dt < closest[gid][0]):
                    closest[gid] = (dt, s)
        ball_point = min(
            (p for i in range(tick - 1, tick + 2) for p in stereo.get(i, ())),
            key=lambda p: abs(p[0] - ts),
            default=None,
        )
        xy = ball_point[1] if ball_point and abs(ball_point[0] - ts) <= 0.06 else None
        scores = []
        for gid, (_, s) in closest.items():
            result = _score(s, view, hit.get("image_xy"), xy)
            if result is None:
                continue
            score, evidence = result
            pid = audit.get(gid, {}).get("canonical_player_id")
            evidence["sample_ms"] = s["take_timestamp_ms"]
            evidence["global_player_id"] = gid
            scores.append((score, pid, s.get("identity_verified") is True and bool(pid), evidence))
        scores.sort(key=lambda r: -r[0])
        best, pid, verified, evidence = scores[0] if scores else (0, None, False, {})
        margin = best - (scores[1][0] if len(scores) > 1 else 0)
        if not scores:
            status, reason = "unassigned", "no_contact_evidence"
        elif best < 0.55:
            status, reason = "unassigned", "too_far"
        elif evidence.get("same_half") is False:
            status, reason = "unassigned", "half_conflict"
        elif not verified:
            status, reason = "unassigned", "identity_unverified"
        elif margin < 0.15:
            status, reason = "ambiguous", "insufficient_margin"
        else:
            status, reason = "confirmed", "unique_match"
        player = pid if status == "confirmed" else None
        diag.update(
            identity_source="bootstrap_binding_audit", ownership_reason=reason, contact_evidence=evidence
        )
        owner = dict(
            hitter_player_id=player,
            hitter_render_slot=None,
            ownership_status=status,
            ownership_confidence=round(best, 4),
        )
        hit.update(
            **owner,
            attribution=dict(
                candidate_id=hit["event_id"],
                status=status,
                player_id=player,
                confidence=round(best, 4),
                score_margin=round(margin, 4),
                method="roster_stereo" if xy else "roster_bbox",
                candidate_scores=[dict(player_id=p, score=round(z, 4)) for z, p, ok, _ in scores if ok],
            ),
        )
        owners[hit["event_id"]] = owner
    for seg in ball.get("segments", []):
        owner = owners.get(seg.get("ownership_source_event_id")) or owners.get(seg.get("start_event_id"))
        if owner:
            seg.update(owner)
        elif seg.get("hitter_player_id"):
            seg.update(
                hitter_player_id=None,
                hitter_render_slot=None,
                ownership_status="unassigned",
                ownership_confidence=None,
            )
