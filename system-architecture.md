# 瞬境系统架构

瞬境按需求分六层组织：采集 → 时空基准 → 感知 → 事件 → 内容生产 → 复核发布，另有一条横向底座。事件层是枢纽，上面并列两条产出线：数据分析报告和精彩集锦。本设计于 2026-12-11 由负责人定稿，完整版（含现有能力对照、精彩事件标签表、迭代路线）见 Notion「11｜系统分层架构（按核心需求）」。Notion 研发任务库的「架构层」字段按本文标注。

## 1. 分层架构（需求视图）

```mermaid
flowchart BT
  L1["L1 采集与媒体<br/>双摄同步录制 · 预录导入 · Take/Track · 可播版视频<br/>需求 1"]
  L2["L2 时空基准<br/>双摄时间对齐 · 同步锚点 · 球场标定 · 统一时钟"]
  L3["L3 感知<br/>四人检测跟踪与全局身份 · 姿态 · 球检测与轨迹<br/>需求 2"]
  L4["L4 事件理解（枢纽）<br/>回合切分 · 发球 · 击球归属 · 落点 · 计分 · 精彩度<br/>需求 3"]
  L5a["L5a 数据分析<br/>指标 · 热力图 · 落点 · 报告<br/>原有核心价值"]
  L5b["L5b 集锦生产<br/>片段定位 · 智能剪辑 · 集锦生成<br/>需求 4 · 5 · 6"]
  L6["L6 复核与发布<br/>人工复核与片段删改 · 比赛库 · 导出分享 · 报告 PDF<br/>需求 7"]
  base["横向底座<br/>任务编排 · 能力 DAG · 产物血缘 · 来源归属 · 质量门 · 可观测 · 运行环境"]

  L1 --> L2 --> L3 --> L4
  L4 --> L5a --> L6
  L4 --> L5b --> L6
  base -.- L1
  base -.- L4
  base -.- L6
```

需求 1–7 来自「AI 体育比赛精彩视频系统」的七项核心功能：视频采集、运动员识别、精彩事件识别、精彩片段定位、AI 智能剪辑、精彩集锦生成、视频管理发布。数据分析是瞬境原有的第八项需求，与集锦并列，不被取代。

| 层 | 对上交付的产物 | 对应现有代码位置 |
| --- | --- | --- |
| L1 采集与媒体 | FieldSession / CaptureTake / Track、带 PTS 的源视频与可播版 | `backend/app/camera/`、`capture_*_service.py`、`video_service.py` |
| L2 时空基准 | 同步标定、场地标定、canonical 时钟 | `dual_camera_sync.py`、`sync_anchor_service.py`、`calibration_service.py`、`frame_timing_provider.py` |
| L3 感知 | 公开身份 Player_1..4 的轨迹、姿态、球观测 | `backend/app/vision/`、`analysis_capabilities/` |
| L4 事件理解 | 回合片段、发球/击球/落点事件、计分状态、精彩度（待建） | `formal_segmentation_service.py`、`canonical_shot_rally_events.py`、`shot_landings.py`、`scoring_fsm.py` |
| L5a 数据分析 | 指标、热力图、落点图、报告 | `performance_insights/`、`real_report_builder.py`、前端报告页 |
| L5b 集锦生产 | 集锦清单与渲染出的视频（待建） | 尚无 |
| L6 复核与发布 | 已复核的片段、导出文件、分享记录 | `segment_edit_service.py`、比赛库页 |
| 横向底座 | 任务状态、产物血缘、来源归属、运行追踪 | `job_orchestration.py`、`analysis_runtime/`、`analysis_run_trace.py` |

## 2. 设计原则

1. 上层只读下层的版本化产物（沿用 modular_v1 的 ArtifactRef 与产物血缘），不直接调用下层模型。
2. 事件时间线是唯一枢纽：报告统计和集锦选段都从同一条「回合 + 事件」时间线取数，时间统一用双摄 canonical 时钟。
3. 匹克球专项事件单独定义，不套用其他运动的规则。
4. 精彩度先用规则（回合时长、移动强度、网前对抗时长、人工计分关键分），球轨迹成熟后再加球速、扣杀等信号。
5. 不确定就标出来，集锦导出前必须可人工删改，复用片段编辑的乐观锁与审计。
6. 原片不动，集锦是记录来源片段的派生文件。
7. 肖像授权与分享范围在 L6 把关；v1.0 单机阶段只做本地导出。

## 3. 实现视图（运行时组件）

需求视图之下，代码按运行时组件组织，两种视图互相对应，不冲突：

| 运行时组件 | 技术 | 承载的层 |
| --- | --- | --- |
| 产品交互层 | React 19 + Vite | L5a/L6 的界面，以及 L1 采集、L2 标定的操作入口 |
| 后端 API 层 | FastAPI | 各层对外接口 |
| 任务编排层 | Job Store + Local Worker | 横向底座 |
| 视觉分析层 | OpenCV + YOLO11 + RTMPose | L3、L4 |
| 数据、模型与科研记录层 | SQLite、本地/外接盘文件、模型权重 | 各层产物与横向底座的血缘记录 |

以下为双摄链路的实现细节记录。

## 4. 双摄 joint_tracking_v2 结果链路（2026-08-13 修复）

双摄分析（`analysisKind=multiview`，`executionMode=joint_tracking_v2`）的结果链路要点：

- **解帧语义**：`JointViewRuntime.get_frame` 必须用 `cv2.CAP_PROP_POS_FRAMES`（帧号）seek；曾误用 `set(0, ...)`（= CAP_PROP_POS_MSEC 毫秒）导致检测跑在错误帧、检测框每 ~5-8 tick 才更新。
- **fused 轨迹时间戳**：`fused_player_trajectory.v2` 样本必带 `timestamp_seconds`（writer 由 `take_timestamp_ms/1000` 派生；composer 读取优先级 `timestamp_seconds` → `take_timestamp_ms/1000` → 0.0）。缺失会导致速度/厨房停留指标全 0、前端小地图按时间窗口过滤后空白。
- **视觉层产物**：joint 模式无 child 单摄产物可继承，由 `joint_visual_artifacts.py` 从 debug trace / fused 轨迹生成：tracking_overlay（框架，从 debug trace 聚合）、heatmaps/scatter（复用 PositionVisualizer）；pose_overlay（骨架）与 player_render_trajectory 显式 `unavailable` + reason（joint 模式未接入 RTMPose / 无逐帧图像坐标）。
- **聚合 stage**：joint 模式 A/B 机位状态取 joint run 完成结论，不读创建后停摆的 `viewRuns`，避免误报 failed。
- **窗口开头副摄外推（2026-08-19 修正，替换旧 `fallback_valid_start`）**：canonical 时间早于 sync `valid_start_seconds`（锚点证据区间起点，如 clipStart=0 时前 3.4s）时，clock 用 affine 映射选最近的真实媒体帧并经 `selection_error` 质量门：媒体内→标记 `available_extrapolated`（source_frame_index 正常递增，debug replay 副摄持续运动，不消费 tracker）；媒体外/超误差门→诚实标记 `unavailable_out_of_media_range` / `unavailable_selection_error`（无帧可显，不再冻结到第一锚点静止帧）。历史 `fallback_valid_start` trace 仍由 renderer 兼容渲染。
- **双摄产物落盘**：capture_take 的 session_dir 位于外接盘（`/Volumes/Elements/项目/匹克球/视频录制/captures/.../analysis/`），含 job 产物与 `multiview/mvr_<run_id>` 调试产物；本机 `backend/data/outputs` 仅存 report/job json。

## 4.1 Global Roster 全局比赛球员名单（2026-08-14）

双摄 `joint_tracking_v2` 的全局身份层采用 **fixed roster**（`stabilize-joint-global-player-roster`）：

- **三级生命周期**：`candidate_N`（未匹配正式观测的暂存，不占 slot、不参与预测）→ `provisional roster occupant`（晋升占 slot，`global_player_1..N`）→ `roster confirmed`（全部 slot 占用且每 occupant 稳定 K tick 或 ≥1 次可靠 cross-view anchoring 后进入 `ROSTER_ACTIVE`）。**slot 占满 ≠ roster 可信**。
- **候选归属规则**：同 `(view_id, view_player_id, epoch)` 强 key 复用 → 跨 epoch 弱 prior → 跨 view canonical geometry 邻域 → 才新建；同 view 两个不同 local players 不得合并；同 tick 同 candidate 每 view 至多一个 observation。
- **晋升**：双视角一致 ≥2 有效 tick（tick 级累积）或单视角 formal identity 稳定 ≥5 tick；候选过期窗口清理（不影响 roster）。
- **ROSTER_ACTIVE 后禁止创建 G5**：unmatched 观测只能 unresolved / recovery / reject；`GlobalPlayerRegistry(expected_player_count=N)`（来自 `match_context`：单打 2 / 双打 4）由 `_allocate_roster_slot()` 分配正式身份。
- **roster 重建边界**：仅 `new_match` / 显式 `roster_reset` / participant-change 才重建；**普通 local identity epoch reset、局盘切换、换边不重建**。
- **两级 continuity**：强绑定 `(view, Player_N, epoch) → global`（epoch reset 失效）+ 弱历史绑定 `(view, Player_N) → global`（epoch reset 后经 geometry/donor/prediction 重新证明回原 global，不无脑继承、不无脑新建）。
- **关联门**：uncertainty-aware（`gate = min(max_reacquire_gate_ft, base_gate_ft + scale×uncertainty)`），稳定连续紧门 / 历史重连随 uncertainty 扩展 / 换人尝试严格门；`PendingReassociation` 多帧强证据（switch_margin + challenger 连续一致）才切换。
- **stale 资格分离**：`uncertainty`/`last_seen_age` 超阈值后 roster 玩家退出普通紧门匹配（不吸附观测），仅经 historical continuity / guided recovery / strong reacquire 回归；confirmed roster 玩家出画不删除。
- **guided 强约束**：confirmed + anchored + guidance 明确 `expected_global_player_id` 的 guided_roi 观测优先恢复 expected；几何不可行 reject（不转投）；同 tick base 证据优先，stale guidance 不覆盖。
- **公开契约（关键）**：内部可讨论 `global_player_N`，但 `compose_joint_result` 经 `global-player-roster.v1`（诊断/映射 contract）把公开轨迹身份统一为 canonical `Player_1..4 / P1..P4`（**reference view binding 决定 display anchor**）；用户可见 trajectory/metrics/heatmap/report **不得出现 `global_player_`**。joint 路径生成与单摄同契约的 `position_visualizations/structured/data.json`（22×10 网格、P1-P4），前端 `StructuredHeatmap` 走 SVG。
- **球员计数**：区分 `expected_player_count` / `roster_occupied_count` / `confirmed_player_count` / `observed_player_count`，报告按实际确认/观测人数如实呈现（不硬写赛制人数）。
- **F1 冻结**：offline refinement 仅补 observation / 改善 fused position，输出 `global_player_id` ⊆ F0 snapshot，不得改 `global → Player_N` 映射、不得分配新 slot。
