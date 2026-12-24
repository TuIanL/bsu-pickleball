"""Score merged contacts against final joint samples, never camera slots."""

from collections import defaultdict
from math import dist, hypot

from .anchor_chain import bindings


# One player cannot strike twice this quickly without the ball going to someone else.
SAME_CONTACT_SEC = 0.4


def _score(sample, balls, xy):
    if xy is not None and sample.get("x_ft") is not None and sample.get("y_ft") is not None:
        d = dist(xy, (sample["x_ft"], sample["y_ft"]))
        side = (xy[1] - 22) * (sample["y_ft"] - 22) >= 0
        return 0.85 * max(0, 1 - d / 8) + 0.15 * side, dict(
            distance_ft=round(d, 3), same_half=side, court_xy=xy
        )
    # The ball has to be next to the player in every camera that saw both. One
    # camera alone cannot tell a near player from a ball far behind them.
    views = {}
    for view, (x, y) in balls.items():
        o = sample["view_observations"].get(view, {})
        if view not in sample.get("contributing_views", []) or o.get("source_track_id") is None:
            continue
        l, t, r, b = o.get("bbox") or (0, 0, 0, 0)
        if b <= t or r <= l:
            continue
        d = hypot(max(l - x, 0, x - r), max(t - y, 0, y - b))
        views[view] = dict(
            distance_px=round(d, 2),
            height_px=round(b - t, 2),
            track_id=o["source_track_id"],
            score=round(max(0, 1 - 2 * d / (b - t)), 4),
        )
    if not views:
        return None
    worst = min(views.values(), key=lambda v: v["score"])
    return worst["score"], dict(
        {k: worst[k] for k in ("distance_px", "height_px", "track_id")}, views=views
    )


def _court_points(ball):
    """Ball positions good enough to say who was close.

    An approximate camera model puts a raised ball up to a dozen feet towards
    the net, so only a metric-qualified scene may decide by court distance.
    """
    # V3 optimizer samples use a segment-local clock. Hybrid v4 uses take time.
    offsets = {}
    if ball.get("schema_version") == "reconstructed_ball_trajectory.v3":
        offsets = {
            w["segment_id"]: w["start_sec"]
            for w in (ball.get("diagnostics") or {}).get("segment_windows", [])
        }
    scene = (ball.get("coordinate_semantics") or {}).get("validity")
    points = defaultdict(list)
    for seg in ball.get("segments", []):
        if seg.get("metric_validity", scene) != "metric_multiview":
            continue
        for s in seg.get("samples", []):
            if (
                s.get("court_xy")
                and s.get("validity") not in {"invalid", "visualization_only"}
                and s.get("source") not in {"model_predicted", "interpolated"}
            ):
                when = s["timestamp_sec"] + offsets.get(seg.get("segment_id"), 0)
                points[round(when * 10)].append((when, s["court_xy"]))
    return points


def _image_points(ball):
    points = defaultdict(lambda: defaultdict(list))
    for seg in ball.get("segments", []):
        for view, path in (seg.get("image_paths_by_view") or {}).items():
            for p in path:
                if p.get("image_xy") and p.get("provenance") == "detected":
                    points[view][round(p["timestamp_sec"] * 10)].append((p["timestamp_sec"], p["image_xy"]))
    return points


def _nearest(points, ts, tolerance):
    tick = round(ts * 10)
    best = min(
        (p for i in range(tick - 1, tick + 2) for p in points.get(i, ())),
        key=lambda p: abs(p[0] - ts),
        default=None,
    )
    return best[1] if best and abs(best[0] - ts) <= tolerance else None


def attribute(ball, samples, entries):
    audit = bindings(entries)
    ball["player_roster"] = [dict(player_id=e["canonical_player_id"]) for e in audit.values()]
    by_time = defaultdict(list)
    for s in samples:
        by_time[round(s["take_timestamp_ms"] / 100)].append(s)
    court, images = _court_points(ball), _image_points(ball)
    owners = {}
    confirmed = []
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
        xy = _nearest(court, ts, 0.06)
        balls = {v: point for v in images if v != view and (point := _nearest(images[v], ts, 0.034))}
        # The published path skips frames the tracker had not locked yet.
        for v, point in (diag.get("image_xy_by_view") or {}).items():
            balls.setdefault(v, point)
        if view and hit.get("image_xy"):
            balls[view] = hit["image_xy"]
        scores = []
        for gid, (_, s) in closest.items():
            result = _score(s, balls, xy)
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
        if status == "confirmed":
            confirmed.append((ts, best, hit, owner))
    # One contact often leaves two turns in the ball path, the bounce before it or
    # the flight after it. Keep the better supported turn, or the later of equals.
    kept = None
    for current in sorted(confirmed, key=lambda c: c[0]):
        loser = None
        if (
            kept
            and current[0] - kept[0] < SAME_CONTACT_SEC
            and current[3]["hitter_player_id"] == kept[3]["hitter_player_id"]
        ):
            loser = kept if current[1] >= kept[1] else current
            _, _, hit, owner = loser
            owner.update(hitter_player_id=None, ownership_status="unassigned")
            hit.update(owner)
            hit["attribution"].update(status="unassigned", player_id=None)
            hit["diagnostics"]["ownership_reason"] = "same_contact"
        if loser is not current:
            kept = current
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
