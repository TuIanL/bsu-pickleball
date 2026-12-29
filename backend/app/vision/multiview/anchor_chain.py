"""Bidirectional raw-track proof on the final (including refined) trajectory."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from math import dist

from .nested_observation_guard import same_fragment

ACCEPTED = {"confirmed_observed", "confirmed_recovered", "interpolated"}
MARGIN = 2.0
RADIUS = 4.0
MAX_GAP_MS = 1500


def bindings(entries):
    valid = [
        e
        for e in entries
        if e.get("confirmed") is True
        and e.get("global_player_id")
        and e.get("canonical_player_id") in {f"Player_{i}" for i in range(1, 5)}
        and e.get("formal_canonical_player_id") == e["canonical_player_id"]
    ]
    ids = Counter(e["global_player_id"] for e in valid)
    players = Counter(e["canonical_player_id"] for e in valid)
    return {
        e["global_player_id"]: e
        for e in valid
        if ids[e["global_player_id"]] == players[e["canonical_player_id"]] == 1
    }


def compact_frame(observations, views):
    """Keep unprojected detections too, for image-space ambiguity tests."""
    frame = defaultdict(dict)
    for o in observations:
        frame[o["view_id"]][str(o["track_id"])] = [
            o.get("canonical_x_ft"),
            o.get("canonical_y_ft"),
            o.get("bbox"),
        ]
    for v, result in views.items():
        for key in ("detections", "candidate_detections"):
            for d in result.get(key) or []:
                frame[v].setdefault(str(d.get("track_id")), [None, None, d.get("bbox")])
    return dict(frame)


def _near(a, b):
    if same_fragment(a[2], b[2]):
        return False
    if None not in (*a[:2], *b[:2]):
        return dist(a[:2], b[:2]) <= RADIUS
    if not a[2] or not b[2]:
        return False
    x, y, r, d = a[2]
    u, v, s, t = b[2]
    return abs(x + r - u - s) < 1.4 * max(r - x, s - u) and abs(d - t) < 0.32 * max(d - y, t - v)


def _raw(s, every_view=False):
    return {
        v: str(o["source_track_id"])
        if o.get("source_track_id") is not None
        else str(o["tracklet_lineage_id"])
        for v, o in s.get("view_observations", {}).items()
        if (every_view or v in s.get("contributing_views", []))
        and (o.get("source_track_id") is not None or o.get("tracklet_lineage_id"))
    }


def verify(samples, entries, frames, detours_from_ms=float("inf")):
    """Trace each player back from the anchor.

    From ``detours_from_ms`` (the first rally) on, a short jump onto someone else's track is
    skipped. Before it, players walk around and trackers swap ids, so any break ends the trace.
    """
    frames = {round(float(t), 3): f for t, f in frames.items()}
    times = sorted(frames)
    groups = defaultdict(list)
    owners = defaultdict(list)
    assigned = {}
    for s in samples:
        s.pop("chain_bracketed", None)
        gid = s["global_player_id"]
        groups[gid].append(s)
        t = round(s["take_timestamp_ms"], 3)
        for v, k in _raw(s).items():
            owners[v, k].append((t, gid))
            assigned[t, v, k] = gid
            point = frames.get(t, {}).get(v, {}).get(k)
            if point and point[2]:
                s["view_observations"][v]["bbox"] = point[2]

    def crowded(t, v, k, gid):
        for q in times[bisect_left(times, t - 100) : bisect_right(times, t + 100)]:
            rows = frames[q].get(v, {})
            if k not in rows:
                continue
            if any(_near(rows[k], b) for other, b in rows.items() if other != k):
                return True
            xy = point(q, v, k)
            if not xy:
                continue
            for u, peers in frames[q].items():
                if u == v:
                    continue
                local = [key for key in peers if (other := point(q, u, key)) and dist(xy, other) <= RADIUS]
                if any(assigned.get((q, u, key), gid) != gid for key in local):
                    return True
                if any(
                    not same_fragment(peers[a][2], peers[b][2])
                    for i, a in enumerate(local)
                    for b in local[i + 1 :]
                ):
                    return True
        return False

    def point(t, v, k):
        row = frames.get(t, {}).get(v, {}).get(k)
        return row[:2] if row and None not in row[:2] else None

    reports = {}
    for gid, e in bindings(entries).items():
        anchor = e.get("anchor_timestamp_ms")
        if anchor is None:
            continue
        rows = sorted(groups[gid], key=lambda s: s["take_timestamp_ms"])
        view = e.get("source_view_id")
        lineage = e.get("tracklet_lineage_id")
        seeds = [
            s
            for s in rows
            if lineage
            and view in _raw(s)
            and abs(s["take_timestamp_ms"] - anchor) <= 500
            and s["view_observations"][view].get("tracklet_lineage_id") == lineage
        ]
        seed = min(seeds, key=lambda s: abs(s["take_timestamp_ms"] - anchor), default=None)
        fallback = "missing_evidence" if not frames else "anchor_lineage_missing" if not seed else None
        report = reports[e["canonical_player_id"]] = dict(
            global_player_id=gid,
            verified_start_ms=anchor,
            fallback_reason=fallback,
            breakpoints=[],
            excluded_views=0,
            downgraded=[],
            downgraded_count=0,
        )
        if not fallback:
            pivot = rows.index(seed)
            detours = set()
            strays = defaultdict(list)
            for backward, sequence in [(True, reversed(rows[:pivot])), (False, rows[pivot + 1 :])]:
                prev = seed
                chain = _raw(seed)
                last = {v: round(seed["take_timestamp_ms"], 3) for v in chain}
                pending = []
                skipped = []
                for s in sequence:
                    t = round(s["take_timestamp_ms"], 3)
                    raw = _raw(s)
                    if not raw:
                        pending.append(s)
                        continue
                    if skipped and abs(t - prev["take_timestamp_ms"]) > MAX_GAP_MS:
                        break
                    # Past a detour, an unchanged track only counts if nobody else held it meanwhile.
                    same = {
                        v
                        for v, k in raw.items()
                        if chain.get(v) == k
                        and not (
                            skipped
                            and any(g != gid and min(t, last[v]) <= q <= max(t, last[v]) for q, g in owners[v, k])
                        )
                    }
                    keep = set(same)
                    clean = (
                        abs(t - prev["take_timestamp_ms"]) <= MAX_GAP_MS
                        and dist((s["x_ft"], s["y_ft"]), (prev["x_ft"], prev["y_ft"])) <= RADIUS
                    )
                    for v, k in raw.items():
                        if v in same:
                            continue
                        xy = point(t, v, k)
                        if not xy or any(g != gid and abs(q - t) <= 1500 for q, g in owners[v, k]):
                            continue
                        isolated = (
                            clean
                            and not any(crowded(t, u, key, gid) for u, key in raw.items())
                            and not any(crowded(last[u], u, old, gid) for u, old in chain.items())
                        )
                        relay = False
                        for u in chain.keys() - {v}:
                            if u not in same and (u in raw or abs(last[u] - t) > 500):
                                continue
                            ref = point(t, u, chain[u])
                            if ref and dist(xy, ref) <= RADIUS:
                                relay = all(
                                    dist(p, ref) >= dist(xy, ref) + MARGIN
                                    if (p := point(t, v, alt))
                                    else not _near(b, frames[t][v][k])
                                    for alt, b in frames[t][v].items()
                                    if alt != k and not same_fragment(b[2], frames[t][v][k][2])
                                )
                        # The old track itself may still be detected, while the
                        # fusion picked its nested crop for one frame.
                        old = chain.get(v)
                        live = frames[t][v]
                        continuing_crop = (
                            old in live
                            and same_fragment(live[k][2], live[old][2])
                            and point(t, v, old)
                            and dist(xy, point(t, v, old)) < 1.0
                            and assigned.get((t, v, old), gid) == gid
                            and not any(_near(live[k], b) for alt, b in live.items() if alt not in (k, old))
                        )
                        if continuing_crop:
                            raw[v] = old
                        if isolated or relay or continuing_crop:
                            keep.add(v)
                    if not keep and backward and skipped:
                        skipped.append(s)
                        continue
                    if not keep:
                        report["breakpoints"].append(
                            dict(
                                timestamp_ms=t,
                                direction="before" if backward else "after",
                                reason="ambiguous_or_discontinuous_track_change",
                                previous=dict(chain),
                                current=dict(raw),
                            )
                        )
                        if backward and t < detours_from_ms:
                            break
                        if backward:
                            # The box may sit on the wrong person for a moment. These samples
                            # stay unverified, but earlier ones may still join the same chain.
                            skipped.append(s)
                            continue
                        keep = set(raw)
                    if skipped:
                        detours |= {id(x) for x in skipped + pending}
                        for x in skipped:
                            for v, k in _raw(x).items():
                                if chain.get(v) != k:
                                    strays[v, k].append(x["take_timestamp_ms"])
                        report["breakpoints"][-1]["rejoined_ms"] = t
                        skipped, pending = [], []
                    if backward:
                        excluded = set(s["contributing_views"]) - keep
                        if excluded:
                            selected = sorted(keep)
                            xy = point(t, selected[0], raw[selected[0]])
                            if not xy:
                                break
                            s.update(
                                x_ft=xy[0],
                                y_ft=xy[1],
                                contributing_views=selected,
                                excluded_identity_views=sorted(excluded),
                                fusion_status="single_view_fallback",
                            )
                            report["excluded_views"] += len(excluded)
                        # A box the fusion already ignored can still carry this name on
                        # screen. If its raw track belongs to someone else, hide it too.
                        foreign = {
                            v
                            for v, k in _raw(s, every_view=True).items()
                            if v not in s["contributing_views"]
                            and any(g != gid and abs(q - t) <= 1500 for q, g in owners[v, k])
                        }
                        if foreign:
                            s["excluded_identity_views"] = sorted(
                                foreign | set(s.get("excluded_identity_views", []))
                            )
                        report["verified_start_ms"] = t
                        for gap in pending:
                            if (
                                gap["identity_status"] == "interpolated"
                                and prev.get("metric_eligible")
                                and s.get("metric_eligible")
                            ):
                                gap["chain_bracketed"] = True
                    pending = []
                    for v in raw:
                        if v in keep:
                            chain[v] = raw[v]
                            last[v] = t
                        else:
                            chain.pop(v, None)
                    prev = s
            # Around a detour, the same stray track may still draw a box that the fusion ignored.
            for s in rows if strays else ():
                hidden = {
                    v
                    for v, k in _raw(s, every_view=True).items()
                    if v not in s["contributing_views"]
                    and any(abs(q - s["take_timestamp_ms"]) <= MAX_GAP_MS for q in strays.get((v, k), ()))
                }
                if hidden:
                    s["excluded_identity_views"] = sorted(hidden | set(s.get("excluded_identity_views", [])))
        else:
            detours = set()
        for s in rows:
            t = round(s["take_timestamp_ms"], 3)
            before = t < anchor
            rejected = before and (
                t < report["verified_start_ms"]
                or id(s) in detours
                or (not _raw(s) and not s.get("chain_bracketed"))
            )
            if rejected:
                reason = fallback or (
                    "chain_break"
                    if t < report["verified_start_ms"]
                    else "detour"
                    if id(s) in detours
                    else "unbracketed"
                )
                spans = report["downgraded"]
                if not spans or t - spans[-1]["end_ms"] > 100 or spans[-1]["reason"] != reason:
                    spans.append(dict(start_ms=t, end_ms=t, reason=reason, count=0))
                spans[-1]["end_ms"] = t
                spans[-1]["count"] += 1
                report["downgraded_count"] += 1
                s.update(identity_status="unverified_pre_anchor", metric_eligible=False)
            s["identity_verified"] = (
                not rejected and s.get("identity_status") in ACCEPTED and bool(s.get("metric_eligible"))
            )
    return reports


def personal_samples(samples, start_ms):
    for s in samples:
        s["personal_metric_eligible"] = bool(
            s.get("identity_verified") and s.get("metric_eligible") and s["take_timestamp_ms"] >= start_ms
        )
    return [s for s in samples if s["personal_metric_eligible"]]
