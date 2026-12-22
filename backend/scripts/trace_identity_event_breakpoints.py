"""Offline PB-015 evidence reader. No app imports, inference or artifact mutation."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

MISSING = "该产物不含此层"
SLOTS = tuple(f"Player_{i}" for i in range(1, 5))
ORIENTATION = {"cam_1": "identity", "cam_2": "rotate_180"}
DIAG = "fused_diagnostics.json"
TRACE = "joint_debug_trace.v1.json"
FUSED = "fused_player_trajectory.json"
EVENT = "shot_rally_events.json"
AUDIT = "bootstrap_binding_audit.json"
BALL = "reconstructed_ball_trajectory.json"


def read(path):
    if path.stat().st_size > 145_000_000:
        raise ValueError(f"Refusing oversized whole-file read: {path.name}")
    with path.open(encoding="utf8") as stream:
        return json.load(stream)


def selected(path, fields):
    """Read only requested top-level blocks of the pipeline's indent=2 JSON."""
    if path.stat().st_size < 4_000_000:
        return {k: v for k, v in read(path).items() if k in fields}
    result = {}
    with path.open("rb") as stream:
        if stream.readline(128).strip() != b"{":
            raise ValueError(f"Expected pretty JSON: {path.name}")
        for line in stream:
            if not line.startswith(b'  "'):
                continue
            key, _, value = line.partition(b": ")
            if key[3:-1].decode() not in fields:
                continue
            buf = bytearray(value)
            if value.strip() in (b"[", b"{"):
                for part in stream:
                    buf.extend(part)
                    if len(buf) > 64_000_000:
                        raise ValueError(f"Oversized block {key!r}")
                    if part.startswith((b"  ]", b"  }")):
                        break
            result[json.loads(key)] = json.loads(buf.rstrip(b", \r\n"))
            if result.keys() == fields:
                break
    return result


def records(path, key):
    """Stream a top-level array of objects from the pretty-printed run format."""
    if path.stat().st_size < 4_000_000:
        yield from read(path)[key]
        return
    with path.open("rb") as stream:
        prefix = f'  "{key}": ['.encode()
        for line in stream:
            if line.startswith(prefix):
                if line.rstrip().rstrip(b",").endswith(b"[]"):
                    return
                if line.rstrip() != prefix:
                    raise ValueError("Expected indent=2 array")
                break
        else:
            raise ValueError(f"Missing {key} in {path.name}")
        buf = bytearray()
        for line in stream:
            if line.startswith(b"  ]") and not buf:
                return
            buf.extend(line)
            if len(buf) > 8_000_000:
                raise ValueError(f"Oversized record in {path.name}")
            if line.startswith(b"    }"):
                yield json.loads(buf.rstrip(b", \r\n"))
                buf.clear()
        raise ValueError(f"Truncated {key}")


def pick(obj, keys):
    return {k: obj[k] for k in keys.split() if k in obj}


def end(y):
    if y is None or not 0 <= y <= 44 or abs(y - 22) <= 1.5:
        return "unknown"
    return "end_a" if y < 22 else "end_b"


def outside(x, y):
    return x is not None and y is not None and not (0 <= x <= 20 and 0 <= y <= 44)


def inspect_job(job, joint=None):
    layers = {}

    def fetch(name, root=job, fields=None):
        path = root / name if root else None
        if not path or not path.is_file():
            layers[name] = MISSING
            return {}
        data = selected(path, fields) if fields else read(path)
        layers[name] = data.get("status", "present")
        if data.get("job_id") not in (None, job.name):
            raise ValueError(f"Job mismatch: {name}")
        return data

    trajectory = fetch(FUSED, fields={"run_id", "capture_take_id"})
    diag = fetch(DIAG, fields={"run_id", "frozen_roster", "perception_funnel",
                               "provisional_replacement_events", "perception_stage_trace", "processed_tick_count", "metric_frame_range"})
    run = trajectory.get("run_id") or diag.get("run_id")
    if run and diag.get("run_id", run) != run:
        raise ValueError("Joint run mismatch")
    roster = fetch("roster.json")
    quality = fetch("four_player_identification_quality.json")
    frozen = diag.get("frozen_roster") or {}
    anchor = frozen.get("anchor_binding_audit") or {}
    bootstrap = fetch(AUDIT)
    conflict_file = "bootstrap_binding_audit_conflict.json"
    conflicts = fetch(conflict_file).get("conflicts", {})
    events = fetch(EVENT)
    layers["frozen_roster"] = frozen.get("status", MISSING)
    layers["anchor_binding_audit"] = anchor.get("status", MISSING)
    layers["event_players"] = len(events.get("players") or []) or MISSING
    slots = {e["canonical_player_id"]: e for e in anchor.get("entries", [])}
    formal = {e["canonical_player_id"]: e for e in bootstrap.get("entries", [])}
    rows = roster.get("players", [])
    candidates = defaultdict(list)
    for row in rows:
        if row.get("player_id"):
            candidates[row["player_id"]].append(row)
    registry = {p: rs[0] for p, rs in candidates.items() if len(rs) == 1}
    mappings = {}
    counts = defaultdict(Counter)
    samples = []
    first = {}
    retained = Counter()
    by_global = defaultdict(list)
    report = dict(job=job.name, joint_run=run, take=trajectory.get("capture_take_id"),
                  layers=layers, orientation_hypothesis=ORIENTATION, mappings=mappings,
                  diagnostics=diag, quality=pick(quality, "verdict attempted_ticks duration_seconds confirmed_roster_count identity_slots hard_invariants"),
                  roster_hash=roster.get("roster_hash"), bootstrap_hash=bootstrap.get("roster_hash"),
                  counts=counts, first=first, examples=samples)

    def issue(layer, reason, source, p=None, ms=None, **extra):
        counts[layer][reason] += 1
        record = dict(job=job.name, joint_run=run, layer=layer, reason=reason,
                      source=source, player=p, mapping_ref=f"$.mappings.{p}" if p else None,
                      seconds=None if ms is None else ms / 1000,
                      basis="take ms" if ms is not None else "aggregate / untimed",
                      orientations=ORIENTATION, evidence_count=1, **extra)
        if ms is not None and p in mappings:
            audit = slots.get(p, {})
            anchor_ms = audit.get("anchor_timestamp_ms")
            start = quality.get("anchor_chain",{}).get(p,{}).get("verified_start_ms")
            record["binding_at_time"] = (
                "verified_interval" if start is not None and ms >= start else
                "unverified" if not audit.get("confirmed") or anchor_ms is None else
                "pre_anchor" if ms < anchor_ms else "joint_snapshot_continuity_unproven"
            )
        if p and (p not in first or (ms is not None and
                  (first[p]["seconds"] is None or ms / 1000 < first[p]["seconds"]))):
            first[p] = record
        key = layer, reason, p
        if retained[key] < 3 or (layer == "Shot/Rally" and p and retained[key] < 50):
            samples.append(record)
            retained[key] += 1

    for p in SLOTS:
        a, b, r = slots.get(p, {}), formal.get(p, {}), registry.get(p, {})
        g = r.get("global_player_id")
        confirmed = bool(a.get("confirmed") and a.get("global_player_id"))
        mappings[p] = dict(joint=a or MISSING, bootstrap=b or MISSING, roster_snapshot=r or MISSING,
                           authority="joint" if confirmed else "unverified",
                           global_player_id=g, canonical_end=a.get("canonical_end"))
        if g:
            by_global[g].append(p)
        if p in conflicts:
            issue("审计", "derived_audit_conflict", f"{conflict_file}#$.conflicts.{p}", p,
                  a.get("anchor_timestamp_ms"), conflict=conflicts[p])
        if len(candidates[p]) > 1:
            issue("审计", "duplicate_registry_slot", "roster.json#$.players", p, rows=candidates[p])
        ms = a.get("anchor_timestamp_ms")
        if a:
            src = f"{DIAG}#$.frozen_roster.anchor_binding_audit.entries[{anchor['entries'].index(a)}]"
            if not confirmed:
                issue("审计", a.get("reason") or "joint_unconfirmed", src, p, ms, candidate=a)
            if bool(r.get("mapping_confirmed")) != confirmed or (confirmed and g != a["global_player_id"]):
                issue("审计", "registry_joint_conflict", src, p, ms)
        if r and (not r.get("mapping_confirmed") or r.get("mapping_method") == "slot_fallback"):
            issue("审计", "registry_unconfirmed", f"roster.json#$.players[{rows.index(r)}]", p)
        if b:
            src = f"{AUDIT}#$.entries[{bootstrap['entries'].index(b)}]"
            if not b.get("confirmed"):
                issue("审计", b.get("reason") or "bootstrap_unconfirmed", src, p, b.get("anchor_timestamp_ms"))
            if a and any(a.get(k) != b.get(k) for k in
                         ("confirmed", "global_player_id", "formal_canonical_player_id", "tracklet_lineage_id", "reason")):
                issue("审计", "audit_disagreement", src, p, ms)
    hashes = {o["roster_hash"] for o in (frozen, anchor, roster, bootstrap) if o.get("roster_hash")}
    if len(hashes) > 1:
        issue("审计", "roster_hash_conflict", DIAG+"#$.frozen_roster", hashes=sorted(hashes))
    for g, players in by_global.items():
        if len(players) > 1:
            issue("审计", "duplicate_global", "roster.json#$.players", global_player_id=g, players=players)

    def owner(g):
        return by_global[g][0] if len(by_global[g]) == 1 else None

    debug = fetch(TRACE, joint, {"run_id"})
    focus = {s.get("contact_ms") for s in events.get("shots", []) if s.get("hitter_player_id")}
    focus.update(a.get("anchor_timestamp_ms") for a in slots.values())
    focus_ticks = {}
    f0 = "f0_refinement_snapshot.v1.json"
    snapshot = fetch(f0, joint, {"run_id"}) if not debug else {}
    if snapshot and snapshot.get("run_id") != run:
        raise ValueError("Snapshot run mismatch")
    checks = defaultdict(Counter)
    timeline = {}
    if snapshot:
        for tick in records(joint / f0, "ticks"):
            timeline[round(tick["canonical_timestamp_ms"])] = (tick["canonical_tick"], tick["reference_frame_index"])
    if debug:
        report["focus_ticks"] = focus_ticks
        duplicate_ticks = set()
        if debug.get("run_id") != run:
            raise ValueError("Trace run mismatch")
        report["views"] = checks
        for i, tick in enumerate(records(joint / TRACE, "ticks")):
            ms = tick["canonical_timestamp_ms"]
            timeline[round(ms)] = (tick["canonical_tick"], tick["reference_frame_index"])
            for view, v in tick["views"].items():
                if round(ms) in focus:
                    focus_ticks.setdefault(str(round(ms)), {})[view] = dict(
                        source=f"{TRACE}#$.ticks[{i}].views.{view}", tick=tick["canonical_tick"],
                        take_ms=ms, **pick(v, "status source_frame_index bindings"),
                        detections=[pick(d, "track_id player_id") for d in v.get("detections", [])],
                        candidates=[d.get("track_id") for d in v.get("candidate_detections", [])],
                        observations=[pick(o, "global_player_id view_player_id track_id local_identity_epoch")
                                      for o in v.get("observations", [])])
                c = checks[view]
                active = {}
                for gid, binding in v.get("bindings", {}).items():
                    if binding.get("visibility") != "observed":
                        continue
                    for k in ("track_id", "tracklet_lineage_id", "view_player_id"):
                        if binding.get(k) is None:
                            continue
                        c["binding_"+k] += 1
                        other = active.setdefault((k, binding[k]), gid)
                        if other != gid:
                            duplicate_ticks.add(tick["canonical_tick"])
                            c["duplicate_"+k] += 1
                            issue("关联", "duplicate_binding_"+k, f"{TRACE}#$.ticks[{i}].views.{view}.bindings",
                                  owner(gid), ms, tick=tick["canonical_tick"], view=view, global_player_id=gid,
                                  competing=other, competing_player=owner(other),
                                  competing_binding=v["bindings"][other], source_frame=v.get("source_frame_index"),
                                  binding=binding)

                c["ticks"] += 1
                for k in ("candidate_detections", "detections", "observations"):
                    c[k] += len(v.get(k, []))
                for j, obs in enumerate(v.get("observations", [])):
                    x, y = obs.get("local_x_ft"), obs.get("local_y_ft")
                    u, w = obs.get("canonical_x_ft"), obs.get("canonical_y_ft")
                    if None in (x, y, u, w) or view not in ORIENTATION:
                        c["uncheckable"] += 1
                        continue
                    if ORIENTATION[view] == "rotate_180":
                        x, y = 20-x, 44-y
                    c[end(w)] += 1
                    src = f"{TRACE}#$.ticks[{i}].views.{view}.observations[{j}]"
                    g = obs.get("global_player_id")
                    meta = dict(tick=tick["canonical_tick"], view=view, canonical_end=end(w),
                                observation=pick(obs, "source_frame_index global_player_id view_player_id track_id local_identity_epoch local_x_ft local_y_ft canonical_x_ft canonical_y_ft"))
                    c.setdefault("example", dict(source=src, seconds=ms/1000, **meta))
                    for reason, bad in (("transform_mismatch", max(abs(u-x), abs(w-y)) > 1e-6),
                                        ("view_outside", outside(u, w))):
                        c[reason] += int(bad)
                        if bad:
                            issue("关联", reason, src, owner(g), ms, **meta)
        report["duplicate_binding_ticks"] = len(duplicate_ticks)
        del debug

    eligible = defaultdict(Counter)
    projection = {p: Counter() for p in SLOTS}
    audited = {p: Counter() for p, a in slots.items() if a.get("confirmed") and a.get("global_player_id")}
    index = {}
    seen = {}
    duplicate_checks = Counter()
    windows = {str(t): defaultdict(Counter) for t in (0, 20, 152, 289, 292, 305, 444, 580)}
    series = records(job / FUSED, "samples") if trajectory else ()
    for i, s in enumerate(series):
        g, ms = s["global_player_id"], s["take_timestamp_ms"]
        p = owner(g)
        t = round(ms)
        src = f"{FUSED}#$.samples[{i}]"
        xy = s.get("x_ft"), s.get("y_ft")
        side = end(xy[1])
        views = {v: pick(o, "source_frame_index source_track_id view_player_id local_identity_epoch tracklet_lineage_id detection_origin")
                 for v, o in s.get("view_observations", {}).items() if o.get("view_player_id") or o.get("source_track_id") is not None}
        meta = dict(global_player_id=g, reference_frame=s.get("reference_frame_index"),
                    tick=timeline.get(t, (None,))[0], views=views, canonical_end=side, xy_ft=xy,
                    metric_eligible=s.get("metric_eligible"))
        keys = [("global", g)]
        if p:
            keys.append(("slot", p))
        for v, o in views.items():
            for k in ("source_track_id", "tracklet_lineage_id", "view_player_id"):
                if o.get(k) is not None:
                    keys.append((k, v, o[k]))
        for key in keys:
            duplicate_checks[key[0]] += 1
            previous = seen.setdefault((ms, key), (src, g))
            if previous[0] != src:
                issue("关联", "duplicate_" + key[0], src, p, ms, competing=previous, key=key, **meta)
        index[t, g] = (src, ms, meta)
        eligible[g]["samples"] += 1
        if s.get("metric_eligible") is not True:
            issue("资格", "not_eligible", src, p, ms, **meta)
            continue
        eligible[g][side] += 1
        if xy[1] is not None:
            eligible[g]["midline_a" if xy[1] < 22 else "midline_b"] += 1
        for center, totals in windows.items():
            if -2000 <= ms - int(center)*1000 < 2000:
                totals[g][side] += 1
        if outside(*xy):
            issue("资格", "eligible_outside", src, p, ms, **meta)
        for slot, totals in audited.items():
            if slots[slot]["global_player_id"] == g:
                totals[side] += 1
                if ms < slots[slot].get("anchor_timestamp_ms", 0):
                    totals["before_anchor"] += 1
        if p:
            projection[p][side] += 1
            a = slots.get(p, {})
            if a.get("canonical_end") and side not in ("unknown", a["canonical_end"]):
                issue("资格", "opposite_snapshot_end", src, p, ms, **meta)
    if trajectory:
        report.update(global_samples=eligible, registry_eligible_projection=projection if roster else MISSING,
                      joint_eligible_projection=audited if anchor else MISSING,
                      uniqueness_checks=duplicate_checks, window_eligible=windows, sample_count=sum(c["samples"] for c in eligible.values()))
    del seen, trajectory

    def trusted(p):
        r, a = registry.get(p, {}), slots.get(p, {})
        return (len(hashes) <= 1 and a.get("confirmed") and r.get("mapping_confirmed") and
                r.get("mapping_method") != "slot_fallback" and
                a.get("global_player_id") == r.get("global_player_id") and
                owner(r.get("global_player_id")) == p)

    hits = {}
    if events.get("shots"):
        layers[BALL] = "present" if (job / BALL).is_file() else MISSING
        if layers[BALL] != MISSING:
            hits = {e["event_id"]: e for e in records(job / BALL, "events")}
    report["provisional_replacement_events"] = diag.get("provisional_replacement_events", [])
    report["anchor_breakpoints"] = {
        p: r.get("breakpoints", []) for p, r in quality.get("anchor_chain", {}).items()
    }

    def identity_source(hit):
        return (hit.get("diagnostics") or {}).get("identity_source") or (
            "local_slot" if hit.get("attribution") else "unknown"
        )

    report["hit_identity_sources"] = dict(
        Counter(identity_source(h) for h in hits.values() if h.get("event_type", "hit") == "hit")
    )
    shot_info = {}
    if events.get("players"):
        report["event_players"] = events["players"]
        for i, player in enumerate(events["players"]):
            if not trusted(player.get("player_id")):
                issue("Shot/Rally", "unverified_event_player", f"{EVENT}#$.players[{i}]", player.get("player_id"))
    if events:
        report["event_summary"] = dict(detail=events.get("detail"), shots=len(events.get("shots", [])),
                                       rallies=len(events.get("rallies", [])), assigned=[])
    if events.get("status") == "failed":
        issue("Shot/Rally", "assembly_failed", EVENT+"#$.detail", detail=events["detail"])
    for i, rally in enumerate(events.get("rallies", [])):
        ctx = rally.get("context") or {}
        if ctx.get("status") != "available":
            issue("Shot/Rally", "rally_context_missing", f"{EVENT}#$.rallies[{i}]", ms=rally["start_ms"],
                  rally_id=rally["rally_id"], context=ctx)
        for team in ("team_a_players", "team_b_players"):
            for player in ctx.get(team, []):
                p = player if isinstance(player, str) else player.get("canonical_player_id")
                if not trusted(p):
                    issue("Shot/Rally", "rally_unverified", f"{EVENT}#$.rallies[{i}].context.{team}",
                          p, rally["start_ms"], rally_id=rally["rally_id"])
    for i, shot in enumerate(events.get("shots", [])):
        p = shot.get("hitter_player_id")
        ms = shot.get("contact_ms")
        if ms is None:
            ms = shot["start_ms"]
        hit = hits.get(shot.get("source_event_id"), {})
        r = registry.get(p, {})
        g = r.get("global_player_id")
        src = f"{EVENT}#$.shots[{i}]"
        meta = pick(shot, "shot_id rally_id contact_ms ownership_source ownership_status source_event_id provenance")
        meta.update(global_player_id=g, identity_source=identity_source(hit), ball_event=pick(hit, "event_id frame_index timestamp_sec hitter_player_id ownership_status"),
                    ball_view=(hit.get("diagnostics") or {}).get("view_id"),
                    attribution=pick(hit.get("attribution") or {}, "candidate_id method player_id status"),
                    trajectory_segments=(shot.get("trajectory") or {}).get("segment_ids"))
        meta["tick"], meta["reference_frame"] = timeline.get(round(ms), (None, None))
        if str(round(ms)) in focus_ticks:
            meta["focus_ref"] = str(round(ms))
        reasons = []
        if not p:
            reasons.append("no_hitter")
        else:
            if shot.get("ownership_status") != "confirmed":
                reasons.append("ownership_unconfirmed")
            if not trusted(p):
                reasons.append("slot_fallback" if r.get("mapping_method") == "slot_fallback" else "unverified_hitter")
            a = slots.get(p, {})
            if a.get("confirmed") and ms < quality.get("anchor_chain",{}).get(p,{}).get("verified_start_ms",a.get("anchor_timestamp_ms", 0)):
                reasons.append("before_anchor")
            if p in conflicts:
                reasons.append("derived_audit_conflict")
            if p in formal and not formal[p].get("confirmed"):
                reasons.append("no_formal_binding")
            if not hit and layers[BALL] != MISSING:
                reasons.append("source_hit_missing")
            if hit and hit.get("hitter_player_id") != p:
                reasons.append("hit_owner_disagreement")
            if g and FUSED in layers and layers[FUSED] != MISSING:
                sample_ms = ((hit.get("diagnostics") or {}).get("contact_evidence") or {}).get("sample_ms", ms)
                row = index.get((round(sample_ms), g))
                if row:
                    meta["sample"] = dict(source=row[0], take_ms=row[1], **row[2])
                    if not row[2]["metric_eligible"]:
                        reasons.append("hitter_ineligible")
                else:
                    reasons.append("no_contact_sample")
            report["event_summary"]["assigned"].append(dict(player=p, source=src, reasons=reasons, **meta))
        shot_info[shot["shot_id"]] = (p, ms, reasons)
        for reason in reasons:
            issue("Shot/Rally", reason, src, p, ms, **meta)
    report["consumption"] = {}
    metric_links = {}
    insights = fetch("performance_insights.json")
    for name, field in (("metric_snapshot.json", "metrics"), ("normalized_metrics.json", "metrics"),
                        ("performance_insights.json", "evidence"), ("performance_insights.json", "findings")):
        data = insights if name == "performance_insights.json" else fetch(name)
        if field not in data:
            continue
        summary = Counter()
        report["consumption"][name+"#"+field] = summary
        if data.get("status") == "failed":
            issue("消费", "failed_"+name, name+"#$.status", detail=data.get("detail"))
        for i, m in enumerate(data[field]):
            p = m.get("subject_id")
            status = m.get("score_eligibility", m.get("status", m.get("rule_eligibility", "published")))
            summary[status] += 1
            if p not in SLOTS:
                continue
            ids = m.get("evidence_ids") or []
            if name == "metric_snapshot.json" and m.get("metric_id"):
                metric_links[m["metric_id"]] = ids
            if not ids and m.get("source_metric_id"):
                ids = metric_links.get(m["source_metric_id"], [])
            bad = [k for k in ids if k in shot_info and (shot_info[k][2] or shot_info[k][0] != p)]
            src = f"{name}#$.{field}[{i}]"
            more = pick(m, "metric_id source_metric_id metric_key id provenance source_artifacts rule_eligibility eligibility_reasons sample_count")
            more.update(status=status, evidence_ids=ids[:8], id_count=len(ids), suspect_shots=bad[:8])
            if bad:
                more["first_link"] = dict(shot_id=bad[0], contact_ms=shot_info[bad[0]][1], reasons=shot_info[bad[0]][2])
                issue("消费", "suspect_shot_"+name, src, p, linked_count=len(bad), **more)
            if status in ("available", "eligible", "published") and not trusted(p):
                issue("消费", "unverified_"+(field if field != "metrics" else name), src, p, **more)
    report["time_basis"] = "take_timestamp_ms / canonical_timestamp_ms; contact_ms rounded ms join, ball frame_index is separate"
    report["sampling"] = "first 3 per reason and player in file order, up to 50 named Shot/Rally cases, full counts"
    for p in SLOTS:
        first.setdefault(p, None)
    report["conclusion"] = ("FAIL：事件组合失败" if events.get("status") == "failed" else
                            "FAIL：身份或派生证据断裂" if quality.get("verdict") == "fail" or counts.get("审计")
                            or any(s["reasons"] for s in report.get("event_summary", {}).get("assigned", []))
                            else "证据不足，未作验收判定")
    return report


def write_report(job, joint, out):
    out = out.resolve()
    if out.is_relative_to("/Volumes/Elements"):
        raise ValueError("Read-only evidence volume")
    if any(out.is_relative_to(root.resolve()) for root in (job, joint) if root):
        raise ValueError("Output inside input")
    if not job.is_dir() or (joint and not joint.is_dir()):
        raise ValueError("Missing input directory")
    report = inspect_job(job, joint)
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"# {job.name} / {report['joint_run']}", "", report["conclusion"], "",
             "按 take 秒排序，先列最早有时间的证据，无时间则列静态记录。映射为审计与名册快照。", ""]
    for name, status in report["layers"].items():
        lines.append(f"- {name} — {status}")
    for layer, reasons in report["counts"].items():
        lines.extend(["", "## "+layer, ""])
        for reason, count in reasons.items():
            example = next(x for x in report["examples"] if x["layer"] == layer and x["reason"] == reason)
            time = "无时标" if example["seconds"] is None else f"{example['seconds']} s"
            lines.append(f"- {reason} × {count} · `{example['source']}` · {time}")
    lines.extend(["", "## 首个断点", ""])
    for p, item in report["first"].items():
        g = report["mappings"][p]["global_player_id"]
        detail = "无可定位记录"
        if item:
            time = "无时标" if item["seconds"] is None else f"{item['seconds']} s"
            detail = f"{item['reason']} · {time} · `{item['source']}`"
        lines.append(f"- {p} / {g} — {detail}")
    if "global_samples" in report:
        lines.extend(["", "## 各 global 的 eligible 数（A / B / unknown）", ""])
        for gid, totals in report["global_samples"].items():
            lines.append(f"- {gid} — {totals['end_a']} / {totals['end_b']} / {totals['unknown']}")
    # Exclusive creation also protects against hard links and pre-existing symlinks.
    for suffix, body in (("json", json.dumps(report, ensure_ascii=False, separators=(",", ":"))),
                         ("md", "\n".join(lines)+"\n")):
        with (out / f"{job.name}.{suffix}").open("x", encoding="utf8") as stream:
            stream.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--joint", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    write_report(args.job, args.joint, args.out)
