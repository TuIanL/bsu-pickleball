# Spec Delta

## ADDED Requirements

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
