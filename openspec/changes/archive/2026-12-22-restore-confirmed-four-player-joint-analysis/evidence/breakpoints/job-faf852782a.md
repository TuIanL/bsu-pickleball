# job-faf852782a / mvr_b6e5d8762956

FAIL：身份或派生证据断裂

按 take 秒排序，先列最早有时间的证据，无时间则列静态记录。映射为审计与名册快照。

- fused_player_trajectory.json — present
- fused_diagnostics.json — present
- roster.json — confirmed
- four_player_identification_quality.json — available
- bootstrap_binding_audit.json — unavailable
- bootstrap_binding_audit_conflict.json — 该产物不含此层
- shot_rally_events.json — available
- frozen_roster — available
- anchor_binding_audit — partial
- event_players — 该产物不含此层
- joint_debug_trace.v1.json — present
- reconstructed_ball_trajectory.json — present
- performance_insights.json — present
- metric_snapshot.json — available
- normalized_metrics.json — available

## 审计

- bootstrap_binding_no_simultaneous_observation × 1 · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[0]` · 55.5 s
- bootstrap_binding_no_formal_observation × 4 · `bootstrap_binding_audit.json#$.entries[0]` · 55.5 s
- audit_disagreement × 4 · `bootstrap_binding_audit.json#$.entries[0]` · 55.5 s
- bootstrap_binding_tracklet_competes_for_slots × 1 · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[2]` · 62.5 s
- anchor_global_end_conflict × 1 · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[3]` · 55.5 s
- registry_joint_conflict × 1 · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[3]` · 55.5 s

## 关联

- transform_mismatch × 4 · `joint_debug_trace.v1.json#$.ticks[4].views.cam_1.observations[0]` · 0.133333 s
- view_outside × 6839 · `joint_debug_trace.v1.json#$.ticks[62].views.cam_1.observations[0]` · 2.066667 s
- duplicate_binding_track_id × 98 · `joint_debug_trace.v1.json#$.ticks[335].views.cam_1.bindings` · 11.166667 s
- duplicate_binding_tracklet_lineage_id × 121 · `joint_debug_trace.v1.json#$.ticks[335].views.cam_1.bindings` · 11.166667 s

## 资格

- not_eligible × 177 · `fused_player_trajectory.json#$.samples[0]` · 0.133333 s
- eligible_outside × 5239 · `fused_player_trajectory.json#$.samples[34]` · 2.066667 s

## Shot/Rally

- rally_context_missing × 8 · `shot_rally_events.json#$.rallies[0]` · 37.25 s
- no_hitter × 112 · `shot_rally_events.json#$.shots[0]` · 17.967 s
- before_anchor × 3 · `shot_rally_events.json#$.shots[9]` · 39.333 s
- no_formal_binding × 3 · `shot_rally_events.json#$.shots[9]` · 39.333 s
- no_contact_sample × 2 · `shot_rally_events.json#$.shots[9]` · 39.333 s

## 消费

- suspect_shot_metric_snapshot.json × 3 · `metric_snapshot.json#$.metrics[6]` · 无时标
- suspect_shot_normalized_metrics.json × 3 · `normalized_metrics.json#$.metrics[8]` · 无时标
- unverified_evidence × 6 · `performance_insights.json#$.evidence[6]` · 无时标
- unverified_findings × 3 · `performance_insights.json#$.findings[3]` · 无时标

## 首个断点

- Player_1 / None — bootstrap_binding_no_simultaneous_observation · 55.5 s · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[0]`
- Player_2 / global_player_1 — transform_mismatch · 2.9 s · `joint_debug_trace.v1.json#$.ticks[87].views.cam_1.observations[1]`
- Player_3 / None — bootstrap_binding_tracklet_competes_for_slots · 62.5 s · `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[2]`
- Player_4 / global_player_4 — transform_mismatch · 0.133333 s · `joint_debug_trace.v1.json#$.ticks[4].views.cam_1.observations[1]`

## 各 global 的 eligible 数（A / B / unknown）

- global_player_3 — 0 / 551 / 1210
- global_player_4 — 0 / 1191 / 1791
- global_player_1 — 1006 / 0 / 1156
- global_player_2 — 478 / 1031 / 1052
