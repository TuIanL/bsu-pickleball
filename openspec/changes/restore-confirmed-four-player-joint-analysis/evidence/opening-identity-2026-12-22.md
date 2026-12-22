# 开场身份与击球归属定位（2026-12-22）

对象：7-20 录制 `ct_9997fa5aedf7`，任务 `job-c8f7d6c2f7`，联合运行 `mvr_fd6175dbc594`（同步 revision 1，0–120 秒）。只读分析，没有改动任何产物。

结论：开场的问题不只是“缺口”。2.73–20.4 秒记在 P1 名下的轨迹其实是 P2；四人质量门槛没有发现这次换人。击球人缺失则是接线问题：一半击球没做归属，另一半用的是 cam_1 的本地槽位编号。

## 1. 开场实际情况（逐帧截图核对）

- 锚点时刻（55.5 秒、57.5 秒）的身份：P1 是穿灰色背心的男生，P2 是穿粉色上衣、黑短裙的女生。P3、P4 在 B 端，开场就在场内。
- 0 到约 11 秒，P1、P2 都在场地右侧围挡外的木地板区，和工作人员在一起（桌子、风扇、冷风机、坐着的人）。P2 大部分时间趴在网柱旁的围挡上，P1 在工作人员桌旁走动，离右边线 8–15 英尺。
- 约 11–20 秒两人并肩沿右侧走向 A 端，约 17–21 秒进场。
- 第一个回合从 37.5 秒开始（`match_state_segmentation.json` 的 `state_timeline`：0–37.5 秒为 `non_play`）。

## 2. 身份链路上发生了什么

数据来源：`joint_debug_trace.v1.json` 的 `ticks[*].views.*.detections / bindings / candidate_detections`、`association_inputs`、`association_decisions`，以及 `fused_player_trajectory.json` 的 `samples[*].view_observations`。截图用原始视频按观测框裁出。

| 时间 | global_player_1（锚定为 P1） | global_player_2（锚定为 P2） |
|---|---|---|
| 2.73–4.77 秒 | P2（cam_1 t25/t28，cam_2 t2→t25） | 4.1 秒起：cam_1 单视角的“假人”，见下 |
| 4.77–10.17 秒 | 无正式样本（P1 的最长缺口 5.40 秒） | 假人 |
| 10.17–20.4 秒 | P2（cam_1 t37/t81/t108/t128，cam_2 t25） | 假人在 11.8 秒后不再出现 |
| 20.5–23.5 秒 | 两人并肩，G1 在 P2 和 P1 之间来回：如 21.0 秒 cam_1 是 P2（t125）、cam_2 是 P1（t91） | 21.8 秒“过期占位替换”接入 P2（cam_1 t125、cam_2 t62） |
| 23.5 秒以后 | P1（cam_2 t91 一直跟到锚点之后） | P2 |

1. **记错人**：G1 在 20.5 秒前有 363 个样本，其中 362 个是 `confirmed_observed`、`confirmed_recovered` 或 `interpolated`，且 `metric_eligible=true`，被计入 P1 的覆盖率和指标，实际是 P2。`four_player_identification_quality.json` 的身份切换数为 0，门槛没有发现这次换人。
2. **假人占位**：cam_1 对同一个 P2 同时输出两个框，例如 3.1 秒 t25 `[1287,91,1359,297]` 与 t28 `[1294,94,1359,244]`，宽度和上沿相同，只有下沿不同，IoU 0.59–0.66，包含度 1.00。t28 的落脚点投到 (23.4, 14.3)，与 cam_2 一致；t25（以及后来的 t46、t49）的下沿更低，落脚点投到网柱旁 (21.5, 21.0)。cam_2 在那里一直没有任何检测。这个只有 cam_1 的“人”成了 G2，占住 A 端第二个名额到 21.8 秒。
   - 现有 `DuplicateTrackSuppressor`（`multi_object_tracker.py:471`）只看 IoU ≥ 0.6 且持续 3 帧，这类上下沿不同的嵌套框经常低于 0.6；即使触发，它保留编号较小的 t25（落脚点错的那个）。
   - 运行计数 `candidate_waiting_for_end_capacity=2152`（`f0_runtime_diagnostics.v1.json#$.association_counters`）。
3. **P1 的 4.77–10.17 秒缺口**：这段 G1 跟的是 P2。cam_2 的锁定槽位在 4.43 秒丢掉 P2 的 t25，后来给了 B 端 P3 的嵌套分身框（6.0 秒 t36 `[900,7,954,153]` 完全落在 P3 的 t16 `[867,5,954,154]` 里，IoU 0.61）；cam_1 的槽位被 P2 的分身框和 B 端两人占着。P2 的 cam_1 t37、cam_2 t25 在 4.8–10.15 秒的 161 个 tick 里一直作为单视角候选存在，但没有一次进入联合层的 `association_inputs`：边线外的候选在进入关联前就被丢掉了。**不能用接收边线外候选来补这个缺口**：补进来的仍是 P2。
4. **P3 的 0.83–3.00 秒缺口**（P3 在场内）：两台相机都给 P3 换了新轨迹（cam_1 0.3 秒 t2→t15，cam_2 0.9 秒 t1→t11/t16），新轨迹在单视角锁定的引导期（1–3 秒）内只是候选。`association_global.py` 的 `_recover_from_unmatched_evidence`（约 1340–1500 行）只接受另一视角的正式、非暂定观测作为支撑，或同一 raw track 曾经绑定过该 global；两个视角都只有候选时一律 `unmatched_recovery_no_eligible_global`（1499 行），尽管两边候选彼此相距约 1 英尺、与 G4 预测相距约 1 英尺。3.0 秒 cam_1 t15 转为正式后才接回。

## 3. 击球人

数据：`reconstructed_ball_trajectory.json#$.events[?(@.event_type=='hit')]`，共 135 个 hit 事件，Shot 层保留 132 个。

- 69 个在 cam_2 的球轨迹上检出，`attribution=null`：`canonical_runner.py` 的 `_resolve_events`（约 760–790 行）只对参考视角（cam_1）做归属。跨视角去重（约 794–812 行）按置信度保留一个，不管哪个带归属。
- 66 个在 cam_1 上检出，用的是 cam_1 自己跟踪会话的本地槽位（`session.build_player_trajectory_artifact`）。本地 `Player_N` 不是名册里的 P：49.87 秒 cam_1 本地 Player_1 是 P3、Player_3 是 P4；116.6 秒本地 Player_1 是 P4、Player_3 是 P3。3 个“已确认”击球人 `Player_2` 都是本地编号，49.87、50.23 秒两次恰好对应 P2。
- 姿态关闭时，击球事件没有 `court_xy`，`_court_side` 对所有人给中性 0.5；`_decide`（`ball_hit_player_attributor.py` 约 270–330 行）按“有的证据”重新归一化，结果是接触窗口里没有样本的球员得 0.375，在场但距离远的得 0.278。63 个击球的最高分多为 0.375、差距 0.097，判为未分配。

## 4. 复现

截图和裁剪脚本在本机 `.runtime/pb015-fix-evidence/`（不进仓库）：

- `opening_sideline.jpg`：0.5、2、4、7、9.5 秒两路原始画面的场边区域；
- `g1_g2.jpg`、`g1_switch.jpg`、`g2_early.jpg`：按 G1/G2 观测框裁出的人；
- `crop_ids.py <秒,秒,...> <global_id,...> <输出.jpg>`：重新生成裁剪图（读取 debug trace 和原始视频，只读）。
