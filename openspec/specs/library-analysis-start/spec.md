# library-analysis-start Specification

## Purpose

定义从素材发起的分析创建流程：未分析素材进入分析创建页，并保证创建页与素材工作区的返回路径正确携带。

## Requirements

### Requirement: 未分析素材进入分析创建页

系统 SHALL 让未开始分析的 LibraryItem 从比赛库卡片 / 素材工作区进入对应的分析创建页，而不是落入分析结果空态。入口分派 SHALL 依据素材类型：
- `sync_recording` 双摄素材且存在 `captureTakeId`：进入双摄协同分析创建页（`MultiViewAnalysisSetupPage`，路径 `/capture/takes/:captureTakeId/analyze?session=:sessionId`）。
- 单摄 `recording` 素材：进入该录制的既有单摄分析入口（预填录制 videoId 的分析创建流程），并带上 `source=recording` 与 `sessionId` 上下文。
- `upload` 素材：进入预填该上传 videoId 的分析创建流程（`?videoId=:sourceId`）。

编制返回路径时 SHALL 携带来源上下文，保证用户在创建页取消/完成后能回到比赛库或该素材工作区，而不是默认任务列表。

#### Scenario: 双摄未分析素材开始分析

- **WHEN** 用户在比赛库打开一个 `sync_recording` 且无 primary 分析、存在 `captureTakeId` 的素材，并触发「开始分析」
- **THEN** 系统 SHALL 导航到 `/capture/takes/:captureTakeId/analyze?session=:sessionId`

#### Scenario: 单摄录制未分析素材开始分析

- **WHEN** 用户对一个未分析的 `recording` 素材触发「开始分析」
- **THEN** 系统 SHALL 进入该录制预填 videoId 的单摄分析入口，并携带 `source=recording&sessionId` 上下文

#### Scenario: 上传素材未分析开始分析

- **WHEN** 用户对一个未分析的 `upload` 素材触发「开始分析」或菜单「重新分析」
- **THEN** 系统 SHALL 导航到 `?videoId=:sourceId` 的上传分析流程，直接以该既有视频开始分析

#### Scenario: 从卡片触发不落入结果空态

- **WHEN** 用户对未分析素材点击「开始分析」
- **THEN** 系统 SHALL NOT 导航到 `?view=analysis` 这类仅在有结果时才渲染数据的空态视图

### Requirement: 分析创建页返回路径正确

分析创建页（`MultiViewAnalysisSetupPage` / 单摄分析流程）SHALL 在取消/退出时正确返回来源（该素材的工作区或比赛库），而非工程任务列表；在 Job 创建成功后 SHALL 统一进入分析进度页（`/analysis/:jobId?return=:上游 return`），并将 `return` 原样转发给进度页，供进度页返回/完成时回到同一来源。

#### Scenario: 创建页取消返回来源

- **WHEN** 用户从素材工作区发起分析类型跳转，随后在创建页取消
- **THEN** 系统 SHALL 返回该素材工作区（`/library/:kind/:sourceId?view=overview`）或比赛库

#### Scenario: 创建成功后进入分析进度页

- **WHEN** 用户从素材工作区发起分析并成功创建 Job
- **THEN** 系统 SHALL 导航到 `/analysis/:jobId?return=<该素材工作区路径>`
- **AND** SHALL NOT 直接回跳素材工作区或任务列表

#### Scenario: 创建成功转发 return

- **WHEN** 分析创建页导航到进度页
- **THEN** 进度页 URL SHALL 携带与创建页一致的上游 `return`（如 `/library/:kind/:sourceId?view=overview`）
- **AND** 创建页 SHALL NOT 丢弃 `return` 或以任务列表路径替代

### Requirement: 素材工作区返回路径的携带

系统 SHALL 在从 Library 素材工作区分派「开始分析」时，为生成的分析创建入口 URL 附加 `return=/library/:kind/:sourceId?view=overview`，作为该次分析的来源契约。

#### Scenario: 未分析素材开始分析携带 return

- **WHEN** 用户在素材工作区对未分析素材触发「开始分析」
- **THEN** 目标创建页 URL SHALL 携带 `return=/library/:kind/:sourceId?view=overview`
- **AND** 该 `return` SHALL 贯穿创建页 → 进度页，直到回到同一工作区

### Requirement: 分析创建请求的来源契约

系统 SHALL 在分析创建请求中接受可选的录制来源声明，并在服务端核验后才写入任务。

单摄请求 MUST 允许省略 `camera_slot`。省略时系统 MUST NOT 拒绝请求，也 MUST NOT 把任何默认视图标识写入来源快照。系统 MUST NOT 为统一契约而把原本可选的单摄字段改为必填。

`camera_slot` 在系统中是**视图标识**，不是来源身份。系统 MUST NOT 仅凭 `camera_slot` 匹配就认定来源已核实；来源核实 MUST 至少同时覆盖 Session 与 Video。当请求显式声明了 `camera_slot` 且该机位在 Take 登记中对应的视频与请求视频不一致时，系统 MUST 判定为来源归属冲突。

未声明任何录制来源的普通上传请求 SHALL 保持既有合法路径。双摄请求 SHALL 继续遵循既有的多视角绑定契约，本要求 MUST NOT 改变其判定逻辑。

#### Scenario: 单摄省略机位

- **WHEN** 单摄分析请求不包含 `camera_slot`
- **THEN** 系统 SHALL 正常创建任务（与变更前一致）
- **AND** 请求不产生默认机位；内部规范机位仅在登记可唯一核验时写入，否则为空

#### Scenario: 单摄显式机位与登记一致

- **WHEN** 单摄请求显式声明 `camera_slot`，且该机位在 Take 登记中对应的视频与请求视频相同
- **THEN** 系统 SHALL 通过来源核验并记录该机位

#### Scenario: 单摄显式机位与登记不一致

- **WHEN** 单摄请求显式声明 `camera_slot`，但该机位登记的视频与请求视频不同
- **THEN** 系统 MUST 返回来源归属冲突（HTTP 409）

#### Scenario: 仅有槽位时按无来源处理

- **WHEN** 请求只提供 `camera_slot` 与 `videoId`，不提供可核实的 Session 或 Take
- **THEN** 系统 MUST NOT 认定来源已核实
- **AND** SHALL 按无来源（普通上传）路径创建任务，且该 `camera_slot` MUST NOT 写入来源快照
- **AND** MUST NOT 因此返回 400——槽位不是来源申报信号

#### Scenario: 普通上传不受影响

- **WHEN** 请求不声明任何录制来源
- **THEN** 系统 SHALL 按既有上传分析路径创建任务
- **AND** MUST NOT 要求补充来源字段

### Requirement: 重复来源声明与显式 Take 边界

顶层字段与 metadata 对同一来源属性重复声明时 MUST 一致；只从一个允许入口声明时 SHALL 由服务端归一化。显式提供但不存在的 Take ID MUST 返回 404，且 MUST NOT 降级为 session-only。

#### Scenario: 重复来源字段冲突

- **WHEN** 顶层与 metadata 同时声明 Session 或机位，但对应值不同
- **THEN** 系统 MUST 返回 HTTP 409 `source_ownership_mismatch`
- **AND** MUST NOT 选择任一值创建任务

#### Scenario: 单入口来源声明归一化

- **WHEN** 一个契约允许的来源入口提供了完整可核验信息，另一个入口未重复声明
- **THEN** 服务端 SHALL 核验并归一化来源
- **AND** MUST NOT 因缺少重复字段而拒绝请求

#### Scenario: 显式 Take 不存在不降级

- **WHEN** 请求显式提供 `capture_take_id` 且该 Take 不存在
- **THEN** 系统 MUST 返回 HTTP 404 `recording_source_not_found`
- **AND** MUST NOT 将请求降级为 session-only
