# structured-heatmap Specification

## Purpose

定义结构化热力图数据的后端输出、前端渲染、交互图例和历史数据缺失时的降级行为，确保数据契约与视觉展示可以独立验证。
## Requirements
### Requirement: 系统暴露结构化热力图数据

后端 SHALL 在 `/api/analysis/jobs/{job_id}/visualization-data` 端点中返回热力图结构化数据，包含 22 行 × 10 列的合并网格计数、最大计数值、球场几何信息，以及已由冻结名册审计确认的每名球员独立网格与展示标签。每个 `heatmaps.players` 元素的 `id` SHALL 为已确认的 canonical `Player_N`，`label` SHALL 为对应 P1..P4；未确认观测 MUST NOT 归入带 P 标签的个人网格。双打 Job SHALL 另提供四个冻结槽位的 `identity_slots` 状态、可用样本数和缺失/未确认原因，使页面能区分“没有识别到人”和“看到了人但无法确认是谁”。匿名有效观测可用于明确标注来源的合并图，MUST NOT 伪装成四人正式热力图。

#### Scenario: 分析完成后返回热力图数据

- **WHEN** 分析任务状态为 `completed`，且 `PositionVisualizer` 已生成 22×10 网格数据
- **THEN** `/visualization-data` 返回的 JSON 中包含 `heatmaps` 对象，含合并 `visual_grid`（`rows: 22`、`cols: 10`、`max_count` 及 `cells: [{row, col, count}]`）与 `players` 数组，每个球员元素有 `id`、`label`、`color` 及独立 `grid`（同样含 `rows/cols/max_count/cells`）
- **AND** 已确认球员的 `id` SHALL 为 canonical `Player_N`，`label` SHALL 为 `P1`..`P4`

#### Scenario: 四人均已确认且有有效轨迹

- **WHEN** 分析任务完成，四个 P 身份均通过审计，且 `PositionVisualizer` 已生成 22×10 网格数据
- **THEN** `/visualization-data` 的 `heatmaps.visual_grid` SHALL 包含 `rows: 22`、`cols: 10`、`max_count` 与 `cells: [{row, col, count}]`
- **AND** `heatmaps.players` SHALL 含四名球员各自的 `id`、`label`、`color` 与独立 `grid`
- **AND** `identity_slots` SHALL 显示四人已确认及各自覆盖情况

#### Scenario: 只有两条未确认轨迹

- **WHEN** 双打任务只有两条 metric-eligible 轨迹且其 P 映射均未确认
- **THEN** `heatmaps.players` SHALL 不把它们命名为 P2/P3
- **AND** `identity_slots` SHALL 列出 P1–P4 的未确认或缺失原因及感知样本情况
- **AND** 页面 SHALL 显示四人识别质量不足

#### Scenario: 无可用坐标点时返回空网格

- **WHEN** 球员轨迹数据中无有效坐标点
- **THEN** `heatmaps.visual_grid.cells` 为空数组、`max_count` 为 0，`heatmaps.players` 为空数组
- **AND** 已冻结的身份槽位 SHALL 仍以缺失状态返回

#### Scenario: 球员网格各自归一化计数

- **WHEN** 构建已确认球员的独立网格
- **THEN** 每名球员的 `grid.max_count` SHALL 使用该球员自身的最大格计数，而非合并网格的全局峰值

#### Scenario: 覆盖率门槛与身份状态口径冲突

- **WHEN** 某 P 槽位的覆盖率门槛判定为通过，而身份审计对同一槽位给出未确认结论
- **THEN** 该球员 SHALL NOT 出现在 `heatmaps.players` 的个人图层中
- **AND** `identity_slots` SHALL 显示其未确认及原因，且已确认有效点为 0
- **AND** 页面 MUST NOT 同时呈现该 P 的个人热力图与「未确认」状态卡

#### Scenario: 个人图层与状态卡共用同一映射

- **WHEN** 页面渲染个人热力图、散点图、位置指标与逐槽位状态卡
- **THEN** 四者 SHALL 消费同一份 `global_player_id → frozen P` 确认映射
- **AND** 任一处判定未确认时，其他各处 SHALL NOT 呈现该 P 的个人图层或 Team 指标
- **AND** 映射来源 SHALL 在产物中标明，冲突时以身份审计为准

#### Scenario: 首回合之前已有身份
- **WHEN** 球员核验起点早于首回合
- **THEN** 个人热力图、散点、距离、速度及厨房线指标 SHALL 仅使用首回合起核验通过的合格样本
- **AND** 核验起点更晚则从核验起点算，核验不可用退回锚点并说明原因

#### Scenario: 双摄最高速度
- **WHEN** 双摄轨迹切换贡献机位并出现单帧定位跳变
- **THEN** 最高速度 SHALL 取至少 0.5 秒内的净位移速度，单帧跳变不得成为最高速度

### Requirement: 前端从结构化数据渲染热力图

前端 SHALL 根据 `StructuredVisualizationData` 中的热力图数据，用 SVG 绘制矢量热力图，包含球场底图与颜色映射网格，并支持按球员图例切换显示。每名球员图层 SHALL 使用其自身网格的 `max_count` 归一化配色。组件 SHALL NOT 向用户显示网格坐标 tooltip 或颜色刻度图例（`max_count` 仅用于内部配色归一化，不作为展示信息）。

#### Scenario: 正常显示热力图

- **WHEN** 前端收到有效热力图数据且存在 `heatmaps.players`
- **THEN** 在 `StructuredHeatmap` 组件中渲染 SVG 球场底图，按当前可见球员图层叠加各自的网格，每个网格颜色使用该球员 `color`，透明度根据该球员 `count / max_count` 比例归一化

#### Scenario: 球员图例切换显示

- **WHEN** 用户点击热力图下方的球员图例按钮
- **THEN** 对应球员的网格图层切换显示/隐藏，其余球员图层不受影响

#### Scenario: 默认显示全部球员图层

- **WHEN** 前端首次渲染含 `heatmaps.players` 的热力图
- **THEN** 所有球员图层默认可见

#### Scenario: 仅合并网格时仍可渲染

- **WHEN** `heatmaps.players` 缺失或为空但 `heatmaps.visual_grid` 存在（旧 JSON）
- **THEN** 组件回退渲染合并 `visual_grid`（蓝渐变到红配色），不展示空白的 SVG 区域

#### Scenario: 悬停不显示开发向提示

- **WHEN** 用户鼠标悬停在热力网格上
- **THEN** 不显示 `"第X行第Y列: Z 次"` 之类的网格坐标 tooltip，也不显示从 0 到 `max_count` 的颜色刻度图例

#### Scenario: 数据不可用时降级显示

- **WHEN** 热力图数据为空或请求失败
- **THEN** 组件降级使用旧 PNG 路径显示，不展示空白的 SVG 区域

#### Scenario: 旧 job 无 structured JSON

- **WHEN** 分析任务是在本变更部署前完成的
- **THEN** `/visualization-data` 返回 404，`StructuredHeatmap` 不渲染，`VisualizationArtifactGallery` 显示旧 PNG

#### Scenario: structured JSON 部分字段缺失

- **WHEN** JSON 存在但 `heatmaps.visual_grid` 字段缺失或为 null
- **THEN** 仅热力图区域降级到 PNG，不影响散点图和轨迹图等其他组件

