# Spec Delta

## ADDED Requirements

### Requirement: 预录导入 Take 的同步必须人工确认

来源类型为 `prerecorded` 的双摄 CaptureTake 没有可信的录制时钟。系统 SHALL NOT 为其推导 `auto_degraded` 同步；在存在有效的 `manual_anchors` 确认之前，无论调用方是否要求人工确认，其同步状态 SHALL 为 `required` 或 `draft`，且 `analysis_allowed` 为 false。人工确认的质量门槛与录制素材相同。

#### Scenario: 刚导入的素材
- **WHEN** 查询一条刚导入、还没有标注锚点的预录 Take 的同步状态
- **THEN** 状态 SHALL 为 `required`，`analysis_allowed` 为 false
- **AND** 原因码 SHALL 包含 `prerecorded_manual_sync_required`

#### Scenario: 已保存草稿但未确认
- **WHEN** 预录 Take 存在锚点草稿但没有有效确认
- **THEN** 状态 SHALL 为 `draft`，`analysis_allowed` 为 false

#### Scenario: 人工确认后
- **WHEN** 用户在工作台为预录 Take 提交满足质量门槛的锚点
- **THEN** 状态 SHALL 为 `confirmed`，`analysis_allowed` 为 true

#### Scenario: 创建双摄分析时缺少同步
- **WHEN** 用户为同步未确认的预录 Take 创建双摄分析
- **THEN** 系统 SHALL NOT 自动生成任何同步 calibration
- **AND** 创建 SHALL 被拒绝，并提示先完成两路同步

### Requirement: 同步工作台加载导入素材

同步锚点工作台 SHALL 能按预录 Take 的登记信息打开两路导入视频及其 source PTS，不依赖同步录制会话；草稿、提交、确认、导出和 timing 修复入口的行为 SHALL 与录制素材一致。

#### Scenario: 从导入素材进入工作台
- **WHEN** 用户从导入素材进入同步锚点工作台
- **THEN** 工作台 SHALL 加载两路视频、相机标识和帧时间
- **AND** SHALL NOT 请求同步录制会话

#### Scenario: 录制素材不受影响
- **WHEN** 用户从同步录制素材进入工作台
- **THEN** 工作台的加载方式和行为 SHALL 与本变更前一致
