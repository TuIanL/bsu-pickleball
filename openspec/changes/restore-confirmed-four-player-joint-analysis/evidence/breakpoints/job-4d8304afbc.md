# job-4d8304afbc / mvr_fc275ad83281

FAIL：身份或派生证据断裂

按 take 秒排序，先列最早有时间的证据，无时间则列静态记录。映射为审计与名册快照。

- fused_player_trajectory.json — present
- fused_diagnostics.json — present
- roster.json — bootstrap
- four_player_identification_quality.json — available
- bootstrap_binding_audit.json — 该产物不含此层
- bootstrap_binding_audit_conflict.json — 该产物不含此层
- shot_rally_events.json — available
- frozen_roster — 该产物不含此层
- anchor_binding_audit — 该产物不含此层
- event_players — 该产物不含此层
- joint_debug_trace.v1.json — 该产物不含此层
- f0_refinement_snapshot.v1.json — present
- reconstructed_ball_trajectory.json — present
- performance_insights.json — present
- metric_snapshot.json — available
- normalized_metrics.json — available

## 审计

- registry_unconfirmed × 4 · `roster.json#$.players[0]` · 无时标

## 资格

- not_eligible × 193 · `fused_player_trajectory.json#$.samples[0]` · 0.133333 s
- eligible_outside × 4136 · `fused_player_trajectory.json#$.samples[45]` · 2.366667 s

## Shot/Rally

- rally_context_missing × 38 · `shot_rally_events.json#$.rallies[0]` · 37.25 s
- no_hitter × 578 · `shot_rally_events.json#$.shots[0]` · 17.967 s
- slot_fallback × 13 · `shot_rally_events.json#$.shots[9]` · 39.333 s
- no_contact_sample × 10 · `shot_rally_events.json#$.shots[71]` · 87.4 s
- hitter_ineligible × 1 · `shot_rally_events.json#$.shots[122]` · 123.7 s
- unverified_hitter × 1 · `shot_rally_events.json#$.shots[476]` · 432.9 s

## 消费

- suspect_shot_metric_snapshot.json × 8 · `metric_snapshot.json#$.metrics[6]` · 无时标
- unverified_metric_snapshot.json × 6 · `metric_snapshot.json#$.metrics[6]` · 无时标
- suspect_shot_normalized_metrics.json × 8 · `normalized_metrics.json#$.metrics[10]` · 无时标
- unverified_evidence × 12 · `performance_insights.json#$.evidence[0]` · 无时标
- unverified_findings × 6 · `performance_insights.json#$.findings[0]` · 无时标

## 首个断点

- Player_1 / global_player_1 — not_eligible · 0.133333 s · `fused_player_trajectory.json#$.samples[0]`
- Player_2 / global_player_3 — not_eligible · 0.3 s · `fused_player_trajectory.json#$.samples[2]`
- Player_3 / global_player_2 — not_eligible · 0.133333 s · `fused_player_trajectory.json#$.samples[1]`
- Player_4 / global_player_4 — not_eligible · 0.4 s · `fused_player_trajectory.json#$.samples[3]`

## 各 global 的 eligible 数（A / B / unknown）

- global_player_1 — 0 / 0 / 0
- global_player_2 — 0 / 2087 / 2196
- global_player_3 — 0 / 2215 / 1864
- global_player_4 — 0 / 0 / 60
