## Context

- 双摄任务的 `fused_player_overlay.json` 按机位给出每名球员的框（`views[view_id].frames[].players[]`），带 `source_frame_index` 与 `timestamp_seconds`，约 30 帧/秒。
- `shot_rally_events.json` 给出击球时刻、击球人、阶段与归属状态。
- 产品与训练数据用的是同一份 RTMPose-m Halpe-26 权重（`4d3e73dd`）和同一套 26 点编号。
- 7-20 的两台相机在球场两端，每名球员总有一台相机拍得较大（框高约 190–425 px），另一台较小（约 104–146 px）。
- 全视频骨架是可选项，且抽样到 15 帧/秒；验收任务 `job-50520ce205` 就没有开启，所以不能依赖它。

## Goals / Non-Goals

**Goals:** 在画面上把"谁、这一拍、正手还是反手"显示出来；拿不准就不显示；失败不影响原有分析；已有任务可以补算。

**Non-Goals:**

- 不判断截击、轻吊、放小球、抽球、高压等。截击需要可靠的落地判断，留到下一阶段。
- 不新增击球检测，不修正击球漏检或认错人；这些误差会原样传到标签上。
- 不支持单机位任务（没有对应的融合人体框），记录为跳过。
- 不把 `stroke_type` 接入统计指标或报告结论。
- 不做实时识别。

## Decisions

**D1 只在已确认的击球上运行。** 条件：`ownership_status == "confirmed"`、有 `hitter_player_id`、`contact_ms`、`rally_id`，且 `stage != "serve"`。旧方案的自建挥拍检测不再需要。

**D2 取人更大的机位。** 在 `[触球 −0.6 s, 触球 +0.4 s]` 内，对每个机位收集击球人的真实观测框（`evidence_type` 为 `base_observed` / `guided_observed` / `refined_observed`，与 `joint_pose_artifacts.py` 口径一致；同帧同一身份出现多次则丢弃该帧）。取框高中位数最大的机位；中位数低于 150 px 或可用帧少于 12 时不判断。不混用两台相机的帧。

不同机位的时间以 overlay 的 `timestamp_seconds`（统一时间）选帧，读图只用该机位自己的 `source_frame_index`。

**D3 自己补算这约 1 秒的骨架。** 用现有 `RTMPose26Adapter` 对选中的帧推理，不读取也不改写 `pose_overlay.json`。这样关掉全视频骨架的任务也能出标签，且帧率与训练一致。整个任务共用一个 adapter 实例；`frame` 按时间顺序读取，避免反复跳转。特征代码直接使用关键点原始分数，不使用 adapter 的 `visible`（它带有跨帧记忆）。

**D4 特征与模型已冻结。** `extract_side_features()` 以身体中心为原点、肩髋距离为单位，所以不需要旧方案的 254 px 缩放。模型是三个浅层树模型的概率均值，用 numpy 求值，与训练端最大误差小于 1e-6，由 `test_stroke_side_model.py` 守住。实现时不要改特征、权重和测试基准。

**D5 把握不足就不显示。** `max(p, 1−p) ≥ 0.7` 才写 `stroke_type`。0.7 来自留一来源验证，7-20 的 12 拍只用于核对，没有用来调参。已知反手偏弱：显示为反手的样本里约 72% 正确，正手约 96%；提高门槛并不能改善反手（0.9 时仍为 72%），所以不靠调门槛解决，靠后续补充反手样本。

**D6 写回已有字段，不新建产物。** `provenance["stroke_classification"]` 记录：

| 字段 | 内容 |
|---|---|
| `status` | `classified` / `withheld` / `failed` |
| `reason` | 未显示时为 `no_observed_view` / `player_too_small` / `insufficient_frames` / `low_confidence` / `inference_error`；已分类时为空 |
| `model_version` | 取自模型文件 |
| `view_id`、`bbox_height_px`、`frame_count` | 实际使用的机位与证据 |
| `backhand_probability` | 模型输出；未推理时为空 |

不满足 D1 的击球不写这个键。产物级摘要（各状态数量、耗时，或整体跳过原因 `disabled` / `unsupported_source` / `pose_runtime_unavailable`）写在 `ShotRallyEventsArtifact.provenance["stroke_classification"]`。provenance 不写本机绝对路径。

**D7 在写 `shot_rally_events.json` 之前调用。** 位置：`generate_and_persist_canonical_events()` 内，`build_metric_snapshot` 之后、`storage.write_json(shot_rally_events...)` 之前。整个调用单独捕获异常：失败时事件照常写出，只是没有标签。单次击球失败只影响该次。开关 `PICKLEBALL_ENABLE_STROKE_CLASSIFICATION` 默认开启；RTMPose 配置或依赖缺失时整体跳过。

**D8 标签画成独立图层。** 只要"动作标签"开关打开（默认开），无论当前显示人体框还是只显示骨架，都在击球人框的上方显示。时间范围为触球前 0.2 s 到触球后 0.8 s，用播放器当前的统一时间判断；同一球员有多次击球落在范围内时取触球时刻最近且已开始的一次。两台相机的画面都显示。只在该球员当前有框时显示，不为标签伪造框。标签不与现有身份文字重叠。

文字映射：`stage == "serve"` → 发球（要求归属已确认）；`forehand` → 正手；`backhand` → 反手；其他 → 不显示。

**D9 补算脚本默认只预览。** `backfill_stroke_labels.py --job <id>` 打印每次击球的结果，不写任何文件；`--output <路径>` 把带标签的副本写到指定位置；`--write` 才替换正式产物，替换前先备份，且只允许改 `stroke_type`、`provenance` 两处。

## Risks / Trade-offs

- **真实素材样本少。** 7-20 只核对了 12 拍，且由 Claude 看图标注，不是独立人工标注。验收时由负责人在画面上复核。
- **反手偏弱。** 三段训练视频差异大：反手判断的正确率分别为 57%、95%、79%，说明换机位或换人会波动。
- **左手持拍未验证。** 训练数据没有持拍手字段。遇到左手球员时，正反手可能整体颠倒；验收记录里要写明，发现后先关闭开关。
- **上游误差会传下来。** 例如 97.9 s 是发球前的持球动作，却被标成发球；42.13 s 认错了击球人。
- **耗时增加。** 全场约几十次击球，每次约 30 张图；记录实测值，若单次击球超过 3 秒需说明。

## Migration Plan

新任务自动带标签；旧任务不变，需要时用补算脚本处理。关闭开关即可停用；已写入的字段不影响旧前端。无数据库迁移。

## Open Questions

- 40.97 s 与 69.9 s 两拍（均为 Player_4）身体遮挡，模型判反手，需负责人看画面确认；不影响开发。
