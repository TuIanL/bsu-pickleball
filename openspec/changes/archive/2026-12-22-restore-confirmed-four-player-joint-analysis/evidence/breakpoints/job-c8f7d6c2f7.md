# job-c8f7d6c2f7 / mvr_fd6175dbc594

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

- view_outside × 11729 · `joint_debug_trace.v1.json#$.ticks[58].views.cam_1.observations[0]` · 1.9333329999999997 s
- duplicate_binding_track_id × 3 · `joint_debug_trace.v1.json#$.ticks[130].views.cam_1.bindings` · 4.333333 s
- duplicate_binding_tracklet_lineage_id × 3 · `joint_debug_trace.v1.json#$.ticks[130].views.cam_1.bindings` · 4.333333 s
- duplicate_view_player_id × 17207 · `fused_player_trajectory.json#$.samples[1]` · 0.1 s

## 资格

- not_eligible × 4 · `fused_player_trajectory.json#$.samples[0]` · 0.1 s
- eligible_outside × 6633 · `fused_player_trajectory.json#$.samples[88]` · 2.4 s

## Shot/Rally

- rally_context_missing × 8 · `shot_rally_events.json#$.rallies[0]` · 37.25 s
- no_hitter × 129 · `shot_rally_events.json#$.shots[0]` · 9.033 s
- before_anchor × 2 · `shot_rally_events.json#$.shots[28]` · 49.867 s
- derived_audit_conflict × 3 · `shot_rally_events.json#$.shots[28]` · 49.867 s

## 消费

- suspect_shot_metric_snapshot.json × 2 · `metric_snapshot.json#$.metrics[6]` · 无时标
- suspect_shot_normalized_metrics.json × 2 · `normalized_metrics.json#$.metrics[11]` · 无时标

## 首个断点

- Player_1 / global_player_1 — view_outside · 2.7 s · `joint_debug_trace.v1.json#$.ticks[81].views.cam_1.observations[1]`
- Player_2 / global_player_2 — view_outside · 4.1 s · `joint_debug_trace.v1.json#$.ticks[123].views.cam_1.observations[3]`
- Player_3 / global_player_4 — duplicate_view_player_id · 0.1 s · `fused_player_trajectory.json#$.samples[1]`
- Player_4 / global_player_3 — not_eligible · 0.1 s · `fused_player_trajectory.json#$.samples[0]`

## 各 global 的 eligible 数（A / B / unknown）

- global_player_3 — 0 / 1799 / 1795
- global_player_4 — 0 / 1658 / 1872
- global_player_1 — 1947 / 0 / 1400
- global_player_2 — 1403 / 0 / 1448
