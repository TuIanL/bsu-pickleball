# job-331787daca / mvr_1ca82fa33b9b

FAIL：身份或派生证据断裂

按 take 秒排序，先列最早有时间的证据，无时间则列静态记录。映射为审计与名册快照。

- fused_player_trajectory.json — present
- fused_diagnostics.json — present
- roster.json — confirmed
- four_player_identification_quality.json — available
- bootstrap_binding_audit.json — available
- bootstrap_binding_audit_conflict.json — present
- shot_rally_events.json — available
- frozen_roster — available
- anchor_binding_audit — available
- event_players — 该产物不含此层
- joint_debug_trace.v1.json — present
- reconstructed_ball_trajectory.json — present
- performance_insights.json — present
- metric_snapshot.json — available
- normalized_metrics.json — available

## 审计

- derived_audit_conflict × 4 · `bootstrap_binding_audit_conflict.json#$.conflicts.Player_1` · 55.5 s

## 关联

- view_outside × 7583 · `joint_debug_trace.v1.json#$.ticks[58].views.cam_1.observations[0]` · 1.9333329999999997 s
- duplicate_view_player_id × 11977 · `fused_player_trajectory.json#$.samples[1]` · 0.133333 s

## 资格

- not_eligible × 4 · `fused_player_trajectory.json#$.samples[0]` · 0.133333 s
- eligible_outside × 5147 · `fused_player_trajectory.json#$.samples[55]` · 1.9333329999999997 s

## Shot/Rally

- rally_context_missing × 8 · `shot_rally_events.json#$.rallies[0]` · 37.25 s
- no_hitter × 111 · `shot_rally_events.json#$.shots[0]` · 17.967 s
- before_anchor × 3 · `shot_rally_events.json#$.shots[9]` · 39.333 s
- derived_audit_conflict × 4 · `shot_rally_events.json#$.shots[9]` · 39.333 s
- no_contact_sample × 3 · `shot_rally_events.json#$.shots[9]` · 39.333 s

## 消费

- suspect_shot_metric_snapshot.json × 3 · `metric_snapshot.json#$.metrics[6]` · 无时标
- suspect_shot_normalized_metrics.json × 3 · `normalized_metrics.json#$.metrics[8]` · 无时标

## 首个断点

- Player_1 / global_player_1 — view_outside · 2.9 s · `joint_debug_trace.v1.json#$.ticks[87].views.cam_1.observations[1]`
- Player_2 / global_player_2 — view_outside · 3.466667 s · `joint_debug_trace.v1.json#$.ticks[104].views.cam_1.observations[2]`
- Player_3 / global_player_4 — duplicate_view_player_id · 0.133333 s · `fused_player_trajectory.json#$.samples[1]`
- Player_4 / global_player_3 — not_eligible · 0.133333 s · `fused_player_trajectory.json#$.samples[0]`

## 各 global 的 eligible 数（A / B / unknown）

- global_player_3 — 0 / 1767 / 1793
- global_player_4 — 0 / 1578 / 1934
- global_player_1 — 1376 / 0 / 615
- global_player_2 — 962 / 0 / 845
