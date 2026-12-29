"""Read-only PB-015 replay. Run from backend with PYTHONPATH=. and JOB RUN OUT."""

import argparse
import json
from pathlib import Path
from collections import Counter
from scripts.trace_identity_event_breakpoints import records, selected, read
from app.services.multiview_result_composer import MultiViewResultComposer, standard_court_metric_points
from app.services.canonical_shot_rally_events import (
    build_shot_rally_events,
    _formal_boundaries_from_plan,
    build_metric_snapshot,
)
from app.vision.multiview.anchor_chain import verify, compact_frame, personal_samples
from app.vision.multiview.roster_hits import attribute
from app.vision.player_tracking_engine.four_player_quality import build_quality_from_joint_artifacts


def metrics(rows, mapping):
    composer = MultiViewResultComposer(storage=object())
    points = standard_court_metric_points(
        composer.fused_to_projected_tracks({"samples": rows}, eligible_only=True, roster_map=mapping)
    )
    values = composer.recompute_metrics({}, None, metric_tracks=points)
    return {
        d.track_id: dict(
            distance_ft=round(d.distance_ft, 2),
            mean_ft_s=round(s.average_speed_ft_per_s, 2),
            max_ft_s=round(s.max_speed_ft_per_s, 2),
            points=len(s.segments) + 1,
            kitchen_s=round(k.kitchen_seconds, 2),
        )
        for d, s, k in zip(values.distances, values.speeds, values.kitchen_dwell, strict=True)
    }


def replay(job, run):
    entries = read(job / "bootstrap_binding_audit.json")["entries"]
    roster = read(job / "roster.json")
    plan = read(job / "match_state_segmentation.json")
    boundaries = _formal_boundaries_from_plan(plan["window_plan"]["windows"])
    start = boundaries[0]["start_ms"]
    assert start == read(job / "shot_rally_events.json")["rallies"][0]["start_ms"]
    diagnostics = selected(
        job / "fused_diagnostics.json",
        {
            "processed_tick_timestamps_ms",
            "frozen_roster",
            "association_counters",
            "candidate_recovery",
            "p1_online_recovery_config",
        },
    )
    frames = {
        t["canonical_timestamp_ms"]: compact_frame(t["association_inputs"], t["views"])
        for t in records(run / "joint_debug_trace.v1.json", "ticks")
    }
    ticks = sorted(frames)
    window = dict(
        start_ms=start,
        end_ms=ticks[-1],
        window_start_ms=ticks[0],
        source="formal_segmentation_plan",
        fallback_reason=None,
    )
    rows = list(records(job / "fused_player_trajectory.json", "samples"))
    mapping = {e["global_player_id"]: e["canonical_player_id"] for e in entries if e["confirmed"]}
    anchors = {e["global_player_id"]: e["anchor_timestamp_ms"] for e in entries}
    before = metrics([s for s in rows if s["take_timestamp_ms"] >= anchors[s["global_player_id"]]], mapping)
    originally_eligible = {id(s) for s in rows if s["metric_eligible"]}
    chain = verify(rows, entries, frames, detours_from_ms=start)
    for p, r in chain.items():
        r["anchor_ms"] = anchors[r["global_player_id"]]
        r["previously_eligible"] = sum(
            s["global_player_id"] == r["global_player_id"]
            and id(s) in originally_eligible
            and s["identity_status"] == "unverified_pre_anchor"
            for s in rows
        )
        r["excluded_after_rally"] = sum(
            s["global_player_id"] == r["global_player_id"]
            and s["take_timestamp_ms"] >= start
            and bool(s.get("excluded_identity_views"))
            for s in rows
        )
    assert chain["Player_1"]["verified_start_ms"] >= 20500 and chain["Player_2"]["verified_start_ms"] >= 21800
    assert (
        chain["Player_3"]["verified_start_ms"] <= 3000
        and abs(chain["Player_4"]["verified_start_ms"] - 100) <= 50
    )
    assert not any(
        s["take_timestamp_ms"] >= start and s["identity_status"] == "unverified_pre_anchor" for s in rows
    )
    del frames
    after = metrics(personal_samples(rows, start), mapping)
    display = read(job / "player_display_diagnostics.json")
    quality = build_quality_from_joint_artifacts(
        job_id=job.name,
        trajectory=dict(samples=rows, evaluation_window=window, anchor_chain=chain),
        roster=roster,
        runtime_diagnostics=diagnostics,
        display_diagnostics=display,
    )
    del display
    output = dict(
        job=job.name,
        run=run.name,
        anchor_chain=chain,
        window=window,
        verdict=quality.verdict,
        hard=quality.hard_invariants,
        reference=quality.full_window_reference,
        official={
            p: s.model_dump(include={"canonical_coverage", "canonical_ticks", "longest_gap_seconds"})
            for p, s in quality.players.items()
        },
        before=before,
        after=after,
    )
    for s in rows:
        for key in list(s):
            if key not in {
                "take_timestamp_ms",
                "global_player_id",
                "identity_verified",
                "view_observations",
                "contributing_views",
                "x_ft",
                "y_ft",
            }:
                del s[key]
        for v, o in s["view_observations"].items():
            s["view_observations"][v] = {k: o.get(k) for k in ("source_track_id", "bbox")}
    ball = read(job / "reconstructed_ball_trajectory.json")
    hits = [e for e in ball["events"] if e["event_type"] == "hit"]

    def summarize():
        stats = {}
        for e in hits:
            ms = e["timestamp_sec"] * 1000
            state = min(plan["state_timeline"], key=lambda x: abs(x["timestamp_ms"] - ms))["state"]
            period = (
                "before"
                if ms < start
                else "in_rally"
                if any(b["start_ms"] <= ms < b["end_ms"] for b in boundaries)
                else "between"
            )
            for key in ["total", state, period, e["diagnostics"]["view_id"]]:
                group = stats.setdefault(
                    key, {k: Counter() for k in ("status", "reason", "player", "method")}
                )
                group["status"][e["ownership_status"]] += 1
                group["reason"][
                    e["diagnostics"].get(
                        "ownership_reason", "local_slot" if e["attribution"] else "not_scored"
                    )
                ] += 1
                group["player"][e["hitter_player_id"] or "-"] += 1
                group["method"][(e["attribution"] or {}).get("method", "none")] += 1
        return stats

    output["old_hits"] = summarize()
    old_confirmed = [e for e in hits if e["ownership_status"] == "confirmed"]
    attribute(ball, rows, entries)
    output["new_hits"] = summarize()
    output["old_confirmed_review"] = [
        dict(
            time=e["timestamp_sec"],
            status=e["ownership_status"],
            player=e["hitter_player_id"],
            reason=e["diagnostics"]["ownership_reason"],
            evidence=e["diagnostics"]["contact_evidence"],
        )
        for e in old_confirmed
    ]
    events = build_shot_rally_events(
        job_id=job.name,
        video_id=None,
        match_format="doubles",
        reconstructed_payload=ball,
        formal_window_plan=boundaries,
    )
    output["shots"] = dict(
        count=len(events.shots),
        status=Counter(s.ownership_status for s in events.shots),
        before=sum(s.contact_ms is not None and s.contact_ms < start for s in events.shots),
        between=sum(
            s.contact_ms is not None and s.contact_ms >= start and not s.rally_id for s in events.shots
        ),
    )
    snapshot = build_metric_snapshot(events, match_format="doubles")
    output["individual_shots"] = {
        m.subject_id: m.sample_count
        for m in snapshot.metrics
        if m.metric_key == "shot_count" and m.scope == "player"
    }
    output["confirmed"] = [
        dict(
            time=e["timestamp_sec"],
            view=e["diagnostics"]["view_id"],
            player=e["hitter_player_id"],
            in_rally=any(b["start_ms"] <= e["timestamp_sec"] * 1000 < b["end_ms"] for b in boundaries),
            evidence=e["diagnostics"]["contact_evidence"],
            margin=e["attribution"]["score_margin"],
        )
        for e in hits
        if e["ownership_status"] == "confirmed"
    ]
    return output


def main():
    parser = argparse.ArgumentParser()
    for key in ("job", "run", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = replay(args.job, args.run)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "replay.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# PB-015 已保存产物离线重放",
        "",
        "仅核验最终轨迹、重算指标和击球归属。未执行跟踪或重建，无法检验新分身抑制和候选恢复的在线效果。",
        "",
        "|球员|核验起点 s|降级数|剔除视角数|首回合覆盖 / 缺口 s|全窗覆盖 / 缺口 s|距离 ft|平均速度 ft/s|界内点数|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for p, r in result["anchor_chain"].items():
        a, b = result["before"][p], result["after"][p]
        cols = [p, str(r["verified_start_ms"] / 1000), str(r["downgraded_count"]), str(r["excluded_views"])]
        for key in ("official", "reference"):
            x = result[key][p]
            cols.append(f"{x['canonical_coverage']:.2%} / {x['longest_gap_seconds']:.3f}")
        cols.extend(f"{a[k]} → {b[k]}" for k in ("distance_ft", "mean_ft_s", "points"))
        lines.append("| " + " | ".join(cols) + " |")
    lines += [
        "",
        "## 核验与指标解释",
        "",
        "评估采用任务绑定的首回合计划，从 37.25 秒到处理末尾，保留回合间隔。全窗参考从 0 秒起算。硬约束覆盖全窗。",
        "",
    ]
    for p, r in result["anchor_chain"].items():
        intervals = (
            "、".join(
                f"{i['start_ms'] / 1000:.3f}–{i['end_ms'] / 1000:.3f} s（{i['count']}）"
                for i in r["downgraded"]
            )
            or "无"
        )
        warnings = (
            "、".join(
                f"{b['timestamp_ms'] / 1000:.3f}" for b in r["breakpoints"] if b["direction"] == "after"
            )
            or "无"
        )
        delta = result["after"][p]["distance_ft"] - result["before"][p]["distance_ft"]
        lines.append(
            f"- {p} 降级区间为 {intervals}，原可计入 {r['previously_eligible']} 条。锚后疑点（秒）为 {warnings}。统计新增 37.25–{r['anchor_ms'] / 1000:g} 秒的界内点及与原序列的衔接，距离增加 {delta:.2f} ft。"
        )
    lines += [
        "",
        "P1 在 20.567 秒两路都离开链，t125 和 t62 稍后归属 P2。P2 在 22.267 秒仅有 t149，无法唯一接到 t94，首条可核验样本为 22.733 秒。P3 原产物从 0.833 到 3 秒缺测，超过独立换轨的 1.5 秒上限。P4 从首个双摄时刻可追溯。37.25 秒以后没有样本因前向核验被降级，锚后疑点只作提示。未逐帧排查同一轨迹内部串号。",
        "",
        "P2 在 39.567–39.600 秒从 cam_2 t143 切到 cam_1 t229，纵坐标从 11.40 跳到 7.77 ft，相邻帧速度达到 109 ft/s。最高速度因此改取至少 0.5 秒内的净位移速度，距离和平均速度沿用原公式，轨迹未平滑或删点。身份连续不能保证定位精度。",
        "",
        "## 击球归属",
        "",
        "按最近的分割状态采样点统计，另按正式回合窗口区分赛前、回合内与间歇。两者边界可能相差半个采样周期。分组原因和按机位计数见 JSON。",
        "",
        "|范围|旧确认|新确认|新未分配|新含糊|新 P1 / P2 / P3 / P4|",
        "|---|---:|---:|---:|---:|---|",
    ]
    for k, v in result["new_hits"].items():
        old = result["old_hits"][k]["status"]
        counts = " / ".join(str(v["player"][f"Player_{i}"]) for i in range(1, 5))
        lines.append(
            f"|{k}|{old['confirmed']}|{v['status']['confirmed']}|{v['status']['unassigned']}|{v['status']['ambiguous']}|{counts}|"
        )
    lines += [
        "",
        f"去重后 {result['shots']['count']} 个 Shot。首回合前 {result['shots']['before']} 个和之后不在回合内的 {result['shots']['between']} 个保留归属，但不计入个人统计。",
        "",
        "计入个人统计的击球："
        + "、".join(f"{p} {n} 次" for p, n in sorted(result["individual_shots"].items()))
        + "。",
        "",
        "旧产物用本地编号确认的击球，重算后为 "
        + "、".join(
            f"{r['time']:.3f} 秒 {r['player'] or r['reason']}" for r in result["old_confirmed_review"]
        )
        + "。",
    ]
    lines += ["", "## 回合内确认的击球", "", "|秒|机位|名册|证据|领先|", "|---:|---|---|---|---:|"]
    for c in result["confirmed"]:
        if not c["in_rally"]:
            continue
        ev = c["evidence"]
        proof = (
            f"场地 {ev['distance_ft']} ft，同半场"
            if "distance_ft" in ev
            else "；".join(
                f"{v} t{x['track_id']} 距框 {x['distance_px']} px，框高 {x['height_px']} px"
                for v, x in sorted(ev["views"].items())
            )
        )
        lines.append(f"|{c['time']:.3f}|{c['view']}|{c['player']}|{proof}|{c['margin']}|")
    (args.out / "replay.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
