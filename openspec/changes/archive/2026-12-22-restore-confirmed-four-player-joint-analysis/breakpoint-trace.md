# PB-015 人物身份与 Shot/Rally 派生证据复核

2026-12-12，take `ct_9997fa5aedf7`，四组历史产物均 **FAIL**。本次没有执行分析、重新归属或修改门槛。最直接的反例是 4d 的 shot-123，署名 P2、名册为 fallback、同刻轨迹不合资格，后续仍有个人描述指标。faf 的三次 P2 署名均在冻结锚点前。9a 事件组合失败，无法用空数组判断击球人数。

**2026-12-13 补充：** 按当前代码同条件重跑 0–120 秒，新任务 `job-331787daca` 仍为 FAIL。四人全部确认、身份硬约束全过；P1/P2 开场没有正式轨迹，P3 开场等待 2.7 秒；shot-010/016/017 仍在锚点前署名给 P2，并进入个人指标。本机这条录制的同步仍是 revision 0。详见[同范围重跑核对](rerun-0-120-2026-12-13.md)。

## 复现

从 worktree 根目录运行，四个目录顺序处理。输出文件独占创建，重跑使用新目录。仓库内的[精简证据](evidence/breakpoints/)按 Job 命名，每组含 JSON 与 Markdown。

```sh
p='/Users/tuian/Documents/大学/竞赛/大创/匹克球/前期展示web/pre-pickleball/backend/.venv/bin/python'
a='/Volumes/Elements/项目/匹克球/视频录制/captures/2026-07-20/take_sync_20260720_121319_e7f03b/analysis'
out=$(mktemp -d /private/tmp/pb015.XXXXXX)
for pair in faf852782a:b6e5d8762956 9a640b069a:c3a620a12ace 141790f07f:2d684ef76c58 4d8304afbc:fc275ad83281
do
  "$p" -B backend/scripts/trace_identity_event_breakpoints.py "$a/job-${pair%:*}" \
    --joint "$a/multiview/mvr_${pair#*:}" --out "$out" || break
done
```

- 大文件按仓库缩进格式分块或逐条读。联合目录可省略，未提供时无法验证 debug 变换。F0 只补 canonical tick 与参考帧，不补观测。所有源路径相对 Job 或 joint 目录，数组下标从 0 开始。JSON 的 counts 为全量，examples 每类每 P 先取三例，署名事件最多 50 例，event_summary.assigned 保留本批全部署名 Shot。first 取最早有时间的异常，同刻按扫描顺序。它标出该槽位关联的最早证据问题，不能推断真人首次丢失。无时标项按静态快照记录。
- F[n] 指 `fused_player_trajectory.json#$.samples[n]`，T[n] 指 `joint_debug_trace.v1.json#$.ticks[n]`，A[n] 指 `fused_diagnostics.json#$.frozen_roster.anchor_binding_audit.entries[n]`。G 为 global_player，L 为机位局部标签，r 为 raw track。快照对应关系见 mappings，实际同刻来源见 views、focus_ticks 和 observation。缺历史映射不能凭最终 P 倒推。未确认与尚未到锚点均不构成正式身份。
- `shot_rally_events.json#$.shots` 按 source_event_id 连到 `reconstructed_ball_trajectory.json#$.events`。署名来源是 BallHitPlayerAttributor 的 bbox_fused，未保存“选择 P 时使用了何种 roster 方法”的调用历史。fallback 数是署名 P 与 roster.json 快照的交集，不能断言归属器直接调用 fallback。触球取 contact_ms，缺失取 start_ms，与 take_timestamp_ms 四舍五入到整毫秒相等才配对。球事件 frame_index 独立于相机源帧。此检查不重放归属器时间窗。
- `metric_snapshot.json` 与 `normalized_metrics.json` 按 subject_id、evidence_ids 和 source_metric_id 查个人行。可疑引用含门控失败和仅展示行。performance_insights 的个人证据与 finding 单列，含 structured_visualization 独立路径，不据此认定源自 Shot。所有类别可重叠，消费按行计。事件 players 数组均空。无署名和缺上下文是证据不足，不能单独归因于跟踪。
- 当前四人质量函数按 y 在 [0,44] 且距 22 大于 1.5 ft 判 A/B，其余 U。标准场线矩形另按 [0,20] × [0,44] ft 闭区间检查，矩形外含底线活动区，不等同于 outside_tracking_area。保留原始 metric_eligible，未把场线外点重判。midline_a/b 只按 y 与 22 比较，用于核对旧文档。

## 四组计数

|Job 简称|名册/审计|关联|资格 false / eligible 矩形外|Shot 未署名 / 署名 / Rally 缺上下文|署名中 fallback / 其余缺 joint 确认 / 无同刻样本 / 同刻 false|可疑引用 snapshot / normalized|无 joint 支持的 available 个人行 / insights eligible 证据 / finding|
|---|---|---|---|---|---|---|---|
|faf|joint 拒绝 3，roster 分歧 1，formal 缺 4，两审计字段差异 4|变换差 4，矩形外 6839，重复 raw 98、lineage 121|177 / 5239|112 / 3 / 8|0 / 0 / 2 / 0，锚前及缺 formal 各 3|3 / 3|0 / 6 / 3|
|9a|未确认 4|该产物不含此层（debug）|726 / 7541|组合失败 1|不可评|两文件各失败 1|不可评 / 12 / 6|
|141|未确认 2|该产物不含此层（debug）|1305 / 15119|577 / 15 / 38|2 / 13 / 11 / 0|11 / 11|8 / 24 / 12|
|4d|未确认 4|该产物不含此层（debug）|193 / 4136|578 / 14 / 38|13 / 1 / 10 / 1|8 / 8|6 / 12 / 6|

三份全片的 frozen_roster、joint 锚点审计和 bootstrap 文件均为“该产物不含此层”。9a 冻结信息仅见[旧验收记录](verification-real-take.md)，hash edfb8e4a…，锚点约 289.083/292.083 秒。两份更早任务同 take、同 canonical frame、joint_tracking_v2、multiview_degraded，result.analysis_window.enabled=false，处理 17615 tick、35230 参考帧。纳入旧归属路径对照，不能假定冻结名册相同。各任务的 quality.duration_seconds 是质量统计跨度，不能替代请求范围。

### 每个槽位按名册快照投影的 eligible 数，A / B / U

|Job|P1|P2|P3|P4|
|---|---|---|---|---|
|faf|未绑定|G1 1006/0/1156|未绑定|G4 0/1191/1791，joint 拒绝|
|9a|G1 0/0/0|G2 0/2135/2192|G3 0/7213/5119|G4 0/0/60|
|141|G1 0/168/1172|G3 2028/0/1079|G2 0/7904/6133|G4 311/7830/6354|
|4d|G1 0/0/0|G3 0/2215/1864|G2 0/2087/2196|G4 0/0/60|

仅 faf 的 P2 获 joint 确认，2162 中 373 个早于锚点。未授权的投影只作查错。faf 的匿名 G2 为 478/1031/1052，G3 为 0/551/1210。按旧中线口径 G2 为 852/1709，G4 全部 2982 在 B 侧，9a 的 16719 个均在 B 侧，与旧记录相符。跨端 G2 和 141 的 G4 需要真人核查，不能据此判定身份交换。

## [job-faf852782a](evidence/breakpoints/job-faf852782a.json) / mvr_b6e5d8762956

0–120 秒，含处理上下文至 120.466667 秒。hash 0abcee71…，A 初始 end_a。两机位 raw 29452+12353，ROI 后数量不变。joint 只确认 P2，quality 报确认 2，roster.mapping_confirmed 为 P2/P4。独立 bootstrap_binding_audit.json 四人均 no_formal_observation。与 joint 的差异中仅 P2 的确认布尔值相反，其余三人拒绝原因不同。旧文件未标出写入者。

|槽位或事件|首个源对象与 take 秒|当时证据与后续断点|
|---|---|---|
|P1|A[0] 55.5|cam_1，A，缺同时观测，无 G|
|P2|T[87].views.cam_1.observations[1] 2.9|r25/L2→G1，本地 (0,0) 与 canonical 不符。A[1] 57.5 才有 r295/L2 epoch61→G1，A|
|P3|A[2] 62.5|cam_1，B，tracklet 竞争，未给出获确认 G 或 raw|
|P4|T[4].views.cam_1.observations[1] 0.133333|r2/局部 2→G4，变换差。A[3] 55.5 候选 r388/L3 epoch0→G2 与 B 端冲突，roster 却指 G4|
|shot-010、016|shots[9]、[15]，39.333、49.867|hit-1180、1496，cam_1 源帧 2360、2992。对应 tick 分别有 G3/G4/G2 和 G4/G2，均无 P2 所指 G1|
|shot-017|shots[16]，50.233|hit-1507，F[3828]，cam_1 帧3014 r280/L2 epoch59→G1，eligible=true，y=-4.358 ft，未证明能接续到 epoch61|
|消费|metric_snapshot.metrics[6] 起，无独立时标|P2 shot_count、return_count、shot_quality_mean 引用上述事件，normalized 9 display_only、7 failed。P4 insights 有 6 条个人证据、3 条 finding|

### 1.3 变换、边界与唯一性

以历史记录 cam_1 identity、cam_2 rotate_180 为待验假设。比较 debug observations 的 local 与 canonical，后者应为 (x,y) 或 (20−x,44−y)，绝对差大于 1e-6 ft 记为不符，仅用于浮点复核。未重投影视频或验证标定本身。

|视角|观测|A/B/U|场线外|不符|重复 raw / lineage|
|---|---:|---|---:|---:|---|
|cam_1|9306|1559/2668/5079|5111|4|73 / 85|
|cam_2|4651|932/1991/1728|1728|0|25 / 36|

cam_1 的 4 例均为 local=(0,0)，tick 4 两例、87、104，疑似缺值占位，无法认定朝向错。cam_2 T[1616] 53.866667 秒帧3230，(4.5531,46.7968)→(15.4469,−2.7968)，变换符合，点在界外。

仅比较同 tick 同机位 visibility=observed 的 bindings，重复按每个键超出第一条的次数，合计涉及 **113 个不同 tick**。T[335].views.cam_1.bindings，11.166667 秒，G1/G2 均 r80、Player_3:epoch:0，G2 的 view_player_id 为空。不能据此说两名已确认 P 重复。最终 fused 按相同 take 时间复核 global、可映射 P、同机位 raw、局部 ID 和 lineage，四份分别检查 9643/17445/34284/8615 行，均未发现重复。faf 只有 5223 行可按名册映射 P。其余任务缺 debug，无法复核早期绑定或机位转换。

## [job-9a640b069a](evidence/breakpoints/job-9a640b069a.json) / mvr_c3a620a12ace

全片，四槽均未确认。最早可见的四条均为 metric_eligible=false。下表及后两表 r 均取 cam_1，tick 由 F0 对时。

|槽位|源 / tick / 秒|名册映射及断点|
|---|---|---|
|P1|F[0] / 4 / 0.133333|G1 r1 fallback|
|P2|F[1] / 4 / 0.133333|G2 r2 fallback|
|P3|F[2] / 9 / 0.3|G3 r1 direct 未确认|
|P4|F[3] / 12 / 0.4|G4 r15 fallback|
|事件与消费|shot_rally_events.detail，汇总无时标|REASON_BINDING_AMBIGUOUS_MATCH 导入失败。snapshot、normalized 均失败，仍有 P2/P3 位置 insights|

1.2 部分定位，按 [中心−2,中心+2) 秒取全量 eligible。0 秒 G3 30，20 秒 G2/G3 各120，152 秒 G2 51、G3 115，289/292/305/444 秒仅 G3 114/118/94/67，580 秒无 eligible。无法从 F0 推出 A 端两人最早在哪一层丢失。

## [job-141790f07f](evidence/breakpoints/job-141790f07f.json) / mvr_2d684ef76c58

旧全片，quality 报 4 人，roster 仅两个 direct 确认，无冻结权威证明。首条均不合资格。

|槽位|源 / tick / 秒|名册映射与局部证据|
|---|---|---|
|P1|F[0] / 34 / 1.133333|G1 r1/L4 fallback|
|P2|F[64] / 95 / 3.166667|G3 r25/L2 direct|
|P3|F[61] / 94 / 3.133333|G2 r15/L1 direct|
|P4|F[85] / 104 / 3.466667|G4 r28/L3 fallback|
|事件|shot-019，53.833；shot-072，87.4|前者 hit-1615→P4，F[3186] G4 r260/L3 epoch0 合资格。后者 hit-2622→P1，G1 无同刻样本。两者都是 fallback 槽|
|消费|metric_snapshot.metrics[6]，无独立时标|P1 shot_count 引用 shot-072。normalized 14 display_only、14 failed|

## [job-4d8304afbc](evidence/breakpoints/job-4d8304afbc.json) / mvr_fc275ad83281

旧全片，四槽均未确认。质量跨度仅 151.366667 秒，事件延续到更晚。首条均不合资格。

|槽位|源 / tick / 秒|名册映射与局部证据|
|---|---|---|
|P1|F[0] / 4 / 0.133333|G1 r1 fallback|
|P2|F[2] / 9 / 0.3|G3 r1 fallback|
|P3|F[1] / 4 / 0.133333|G2 r2 direct 未确认|
|P4|F[3] / 12 / 0.4|G4 r15 fallback|
|事件|shot-123，123.7，hit-3711|P2→G3，F[7116] 帧7422 r521/L1 epoch36，cam_2 帧7420 r173/L3，metric_eligible=false|
|事件|shot-477，432.9，hit-12987|P3→G2 无样本。141 同 ID 也指 P3，不能跨任务借轨迹|
|消费|metric_snapshot.metrics[6] 起，无独立时标|P1 shot_count 引用 shot-072。normalized 12 display_only、11 failed|

## 与 Windows 记录交叉核对

- [七月核查](../../../../docs/archive/2026-10/四人身份七月素材核查_2026-10-26.md) 的旧两任务 fail、3615 tick 和正式覆盖不足一致。旧 cam_2 首个观测约 53.87 秒，与[同步复核](../../../../docs/archive/2026-10/四人身份开场同步核查_2026-10-27.md)吻合。后续同步已前移至 0.10 秒，输入和名册不能混用。
- [占位修复](../../../../docs/archive/2026-10/四人跟踪占位修复复测_2026-10-27.md) 的 0–120 秒仍 fail。[进场后](../../../../docs/archive/2026-10/四人进场后验收_2026-10-27.md) 的 30–120 秒独立 pass 与派生审计缺 formal 可同时存在，和本次发现的层间分歧一致。未复验其通过数值。
- [11 月整段](../../../../docs/archive/2026-10/三项续推与整段复验_2026-11-01.md) job-0d8ec77a76 的 30–587.15 秒，29/29 稀疏样本通过，严格 FAIL 仅剩 P3 152.1–162.8 秒和 P2 300.966667–310.3 秒。[11 月 3 日](../../../../docs/archive/2026-10/长缺口定位_2026-11-03.md) 记录 P3 cam_1 r239、cam_2 r279 和 P2 cam_2 r708 分别有 67、10、11 个 outside_tracking_area 候选，早于 global 关联被过滤。与“可见、身份、位置资格须分开”一致。旧任务在这些时间也有缺口，但缺新 trace、同人证据和相同配置，无法复现其归因。场线外计数不能与该门控计数比较。
