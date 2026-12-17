# library-item-projection Specification

## Purpose

定义统一的 LibraryItem 投影：与 AnalysisJob identity 分离的资产身份、三轴生命周期状态与 source-specific 状态映射，以及 Primary Analysis Selection 与双摄封面机位流地址。

## Requirements

### Requirement: 统一 LibraryItem 投影

系统 SHALL 将 upload / recording / sync_recording 三类来源投影为统一的 `LibraryItemViewModel`，作为用户层主对象，暴露统一身份、三轴生命周期状态（media × availability × analysis）、统一展示状态（displayState）与展示元数据。

#### Scenario: 三类来源统一被投影为 LibraryItem
- **WHEN** 前端存在一个 upload video、一个 RecordingSession、一个 SyncRecordingSession
- **THEN** 三类数据均 SHALL 投影为 `LibraryItemViewModel`，且携带各自的 `LibraryItemRef`（kind + sourceId）

#### Scenario: 展示元数据
- **WHEN** 渲染某个 LibraryItem
- **THEN** 系统 SHALL 提供 title、displayState、thumbnailUrl、previewUrl、sourceType、matchFormat、cameraSetup、startedAt、durationSec、venue、courtName 等字段（缺失时隐藏对应展示而非伪造）

#### Scenario: 语义化标题
- **WHEN** 渲染某 LibraryItem 的标题
- **THEN** 系统 SHALL 按分析 metadata.matchTitle → FieldSession 标题 →「时间 + 比赛形式」→ raw id 的优先级解析语义标题
- **AND** `court_name` 只作为 `courtName` 次要 metadata，SHALL NOT 直接当作用户可见主标题

### Requirement: LibraryItem identity 与 AnalysisJob identity 分离

LibraryItem 的稳定身份（`LibraryItemRef`）SHALL 与 AnalysisJob 解耦；AnalysisJob 的存在与变化不得改变 LibraryItem 的 URL 或主卡身份。

#### Scenario: 重跑分析不改变 LibraryItem 身份
- **WHEN** 同一 SyncRecordingSession 下先后创建 Parent Job #1、#2
- **THEN** 前端仍只显示 `sync_recording:sr-123` 一张卡，URL `/library/sync/sr-123?view=analysis` 不失效
- **AND** `primaryAnalysisJobId` 跟随 D9 契约变化，但 `LibraryItemRef` 不变

#### Scenario: 双摄分析的子 job 不单独生成主卡
- **WHEN** 一个同步录制产生 Parent Job 与 A/B 单摄 child job
- **THEN** 用户层只呈现该录制对应的单一稳定卡片，child job 不产生额外 Library 主卡

### Requirement: Upload 拥有独立资产生命周期

Upload LibraryItem 的资产身份（`videoId`）SHALL 独立于任一 AnalysisJob 存在；删除 AnalysisJob MUST NOT 摧毁 Library source video，删除源视频 SHALL 为经 LibraryItem 显式触发的独立动作。

#### Scenario: 只读 video catalog 可枚举上传资产
- **WHEN** 前端需要列出所有独立上传视频
- **THEN** 系统 SHALL 通过只读 `GET /api/videos` 枚举现有 VideoMetadata，而非依赖 `listAnalysisJobs()` 反推

#### Scenario: 删除 Job 不删除源视频
- **WHEN** 用户在 Engineering Console 删除最后一个引用某 upload video 的 AnalysisJob
- **THEN** 系统 SHALL 仅删除该 job 及其 artifacts
- **AND** SHALL NOT 连带删除 source video，LibraryItem(upload) 继续存在

#### Scenario: 删除源视频为独立动作
- **WHEN** 用户删除 Library 中的源视频
- **THEN** 系统 SHALL 显式执行删除，并对该视频关联的 AnalysisJob 另行处理（如提示/级联分析产物）

### Requirement: 三轴生命周期状态

LibraryItem SHALL 使用正交的媒体生命周期（mediaState）、可访问性（availabilityState）与分析生命周期（analysisState），而非单一合并状态；并额外派生统一的用户展示状态 `displayState`（待处理 / 正在分析 / 分析完成 / 失败 / 待合并 等）供 UI 直接消费。

#### Scenario: 状态派生
- **WHEN** mediaState 为 `ready` 且 analysisState 为 `running`
- **THEN** UI 显示「正在分析 62%」

#### Scenario: 录制中
- **WHEN** mediaState 为 `recording`
- **THEN** UI 显示「正在录制」

#### Scenario: 分析完成/失败
- **WHEN** mediaState 为 `ready` 且 analysisState 为 `succeeded`
- **THEN** UI 显示「分析完成」
- **WHEN** analysisState 为 `failed`
- **THEN** UI 显示「分析失败」

#### Scenario: 存储暂不可用不等同于失败
- **WHEN** mediaState 为 `ready`、analysisState 为 `succeeded` 且 availabilityState 为 `unavailable`（如外置存储掉线）
- **THEN** UI SHALL 显示「分析完成 · 视频存储暂不可用」
- **AND** SHALL NOT 将 mediaState 解释为 `failed`

#### Scenario: displayState 统一派生
- **WHEN** Adapter 投影一个 LibraryItem
- **THEN** 系统 SHALL 派生 `displayState`：requiredAction=merge → 待合并；mediaState=ready 且 analysisState=running → 正在分析；analysisState=succeeded → 分析完成；analysisState=failed → 分析失败；其余 → 待处理
- **AND** UI 的「状态筛选」SHALL 消费 `displayState` 而非直接读取底层多轴状态

#### Scenario: displayState 与底层状态解耦
- **WHEN** mediaState=ready 且 analysisState=running
- **THEN** `displayState` SHALL 为「正在分析」
- **AND** 系统 SHALL NOT 将其落入「已完成」筛选

### Requirement: source-specific 状态映射与 requiredAction

LibraryItemAdapter SHALL 以显式的 source-specific 映射表将各来源源状态转换为 ViewModel 三轴状态与 `requiredAction`，不得简单合并为单一 mediaState。

#### Scenario: sync merge pending 映射为需合并动作
- **WHEN** SyncRecordingSession 的 merge_status 为 `pending`
- **THEN** Adapter SHALL 映射为 mediaState=processing + `requiredAction=merge_required`
- **AND** UI SHALL 提供「合并视频」操作，而非仅显示「处理中」

#### Scenario: sync merge running
- **WHEN** merge_status 为 `running`
- **THEN** Adapter SHALL 映射为 mediaState=processing + `requiredAction=none`

### Requirement: Primary Analysis Selection

LibraryItem 的 `primaryAnalysisJobId` SHALL 由显式契约决定，`latestPublicAnalysisJobId` 不作为正确语义；internal child 与 A/B 工程单摄 MUST NOT 成为 primary 结果。

#### Scenario: 双摄 primary 取 multiview Parent
- **WHEN** 一个 sync_recording 会话同时存在 multiview Parent 与 A/B public single-view job
- **THEN** `primaryAnalysisJobId` SHALL 选取该会话最新 public `analysisKind=multiview` Parent
- **AND** A/B public single-view SHALL NOT 成为 primary

#### Scenario: recording/upload primary 取单摄
- **WHEN** 素材为 recording 或 upload
- **THEN** `primaryAnalysisJobId` SHALL 选取匹配 sourceId（recordingSessionId==sourceId 或 videoId==sourceId）的最新 public single-view 任务

#### Scenario: analysisHistoryCount
- **WHEN** ViewModel 渲染
- **THEN** 系统 SHALL 提供 `analysisHistoryCount` 以展示历史分析数量

### Requirement: 双摄封面机位流地址

`sync_recording` 的展示元数据 SHALL 暴露两路机位流地址（`cam_1`/`cam_2`），供双摄封面左右拼接渲染；`coverVideoUrl` 作为兼容字段保留。

#### Scenario: 双摄投影暴露机位流
- **WHEN** `libraryAdapter` 投影一个 `sync_recording` LibraryItem 且 `registered_video_ids.cam_1/cam_2` 存在
- **THEN** ViewModel SHALL 携带 `cameraCoverSources: { cam_1?: string; cam_2?: string }`，其值由 `getVideoStreamUrl()` 构建
- **AND** `buildLibraryItems` 与 `resolveLibraryItemByRef` 两处 SHALL 保持一致

#### Scenario: 机位流缺失
- **WHEN** 某一路（或两路）`registered_video_ids` 不存在
- **THEN** 对应字段 SHALL 省略（undefined），由封面渲染层据此做占位/退让，而非伪造

### Requirement: 预录导入双摄素材投影

系统 SHALL 把每条有效的预录导入素材投影为一张双摄 LibraryItem：kind 为 `prerecorded`，sourceId 为其 take_id，带「导入」来源标识、两路机位封面流、时长、比赛形式和标题。媒体状态 SHALL 为就绪，且不提供合并类动作；尚未完成的导入任务 SHALL NOT 生成卡片。

#### Scenario: 导入完成后出现在比赛库
- **WHEN** 一次导入完成
- **THEN** 比赛库 SHALL 出现一张带「导入」标识的双摄卡片
- **AND** 该卡片 SHALL 携带 `cameraCoverSources.cam_1` 与 `cameraCoverSources.cam_2`

#### Scenario: 按来源筛选
- **WHEN** 用户在比赛库按来源选择「导入」
- **THEN** 列表 SHALL 只显示预录导入素材

#### Scenario: 详情地址稳定
- **WHEN** 用户打开一条导入素材的详情
- **THEN** 地址 SHALL 为 `/library/prerecorded/{takeId}`
- **AND** 重跑分析 SHALL NOT 改变该地址或生成新卡片

#### Scenario: 导入中的任务不生成卡片
- **WHEN** 某个导入任务仍在运行或已失败
- **THEN** 比赛库 SHALL NOT 为它显示卡片

### Requirement: 预录导入素材的动作与分析归属

导入素材的主 CTA SHALL 进入双摄分析向导；primary 分析 SHALL 取 `capture_take_id` 等于该 take_id 的最新 public multiview Parent。标题与日期编辑 SHALL 写入该导入素材自身的展示字段，不修改 FieldSession 和其它素材。本期 SHALL NOT 为导入素材提供 A/B 单机位分析入口。

#### Scenario: 进入双摄分析
- **WHEN** 用户点击导入素材的双摄分析 CTA
- **THEN** 系统 SHALL 导航到 `/capture/takes/{takeId}/analyze`

#### Scenario: 分析结果归属
- **WHEN** 存在 metadata.capture_take_id 等于该 take_id 的 multiview Parent
- **THEN** 该卡片的 `primaryAnalysisJobId` SHALL 为其中最新的 public Parent

#### Scenario: 编辑标题或日期
- **WHEN** 用户修改一条导入素材的标题或日期
- **THEN** 系统 SHALL 只更新该导入素材的展示字段
- **AND** 其它素材的标题和日期 SHALL 不变
