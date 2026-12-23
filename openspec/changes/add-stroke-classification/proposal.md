> **状态：进行中（2026-12-23 负责人决定正式开发）**。本版取代 2026-12-09 搁置的旧方案（单机位、四类动作、自建挥拍检测、独立产物与接口）。对应 Notion 任务：PB-016（主）、PB-009（训练与产品的数据口径）。

## Why

负责人希望在视频分析画面里，直接在球员的人体框或骨架上看到这一拍是什么动作。产品里 `ShotEvent.stroke_type` 字段早已存在，但从未写入，前端也没有显示。

2026-12-23 用现有数据和 7-20 双摄素材重新验证后，旧方案的前提变了：

- PB-015 之后，系统已经能给出"谁在什么时刻击球"，不需要再自建挥拍检测和击球人归属。
- 原四类模型（截击 / 轻吊 / 放小球 / 正手抽球）留一来源验证约 65%，不足以逐拍显示；"网前球 / 后场球"模型在真实双摄素材上 12 拍只对 9 拍，也不采用。
- 用同一批人工核对样本改判**正手 / 反手**可行：849 条样本、3 段来源视频，留一来源准确率 87.0%（全猜正手为 79.0%）。只显示把握 ≥0.7 的结果时，覆盖 91.8%，准确率 90.6%。
- 7-20 素材 0–120 s 的 12 个非发球击球，取人更大的机位时：9 个判对，1 个把握不足，2 个正手被误判为反手（负责人确认）。因此首版只输出发球和正手，反手保留概率、不显示。取人更小的机位时 12 个只对 3 个，不可用。

## What Changes

- 新增正手 / 反手分类：只对系统已确认击球人的回合内击球运行；每次击球选人更大的机位，在触球前后约 1 秒补算骨架，再用冻结的树模型判断。
- 把结果写入已有的 `ShotEvent.stroke_type`（`forehand` / `backhand` / 空），判断依据写入 `ShotEvent.provenance["stroke_classification"]`。
- 发球沿用已有的 `stage == "serve"`，不经过模型。
- 把握不足、人太小、看不清时不显示标签，并记录原因。
- 视频画面在击球人的框或骨架上方短暂显示"发球 / 正手 / 反手"；击球时序图的提示同步显示。
- 新增一个补算脚本，给已完成的双摄任务补上标签，默认只预览、不写入。
- 模型文件、特征代码和一致性测试已随本 change 提交（`stroke_side_model.v1.json`、`side_model.py`、`test_stroke_side_model.py`）。

## Capabilities

### New Capabilities

- `stroke-classification`：对已确认的击球给出正手 / 反手，包括运行范围、机位选择、不显示的条件、写入位置、失败隔离与画面展示

### Modified Capabilities

- 无。`shot-rally-events.v1` 已有 `stroke_type` 与 `provenance` 字段，契约不变。

## Impact

- 后端：新增 `backend/app/vision/stroke_classification/`（模型部分已提交）与 `backend/app/services/stroke_labels.py`；在 `canonical_shot_rally_events.py` 写产物前调用；`config.py` 增加一个开关；新增 `backend/scripts/backfill_stroke_labels.py`
- 前端：`VideoAnalysisCard.tsx`、`VisionPage.tsx`、`rallyShotTimeline.ts`、`RallyShotTimeline.tsx`
- 不新增 API，不改数据库，不新增运行时依赖（不引入 `xgboost`）
- 分析耗时：每次击球约多算 30 张人体图；实际耗时在验收时记录
