# Spec Delta

## ADDED Requirements

### Requirement: 双摄向导支持预录导入素材

双摄向导 SHALL 支持来源类型为 `prerecorded` 的 CaptureTake：从导入记录读取两路 registered video、相机标识、时长、帧率和比赛形式，不依赖同步录制会话。创建的 multiview 任务 metadata SHALL 携带该 take_id 作为 `capture_take_id`。标定、朝向、同步门控和 preflight SHALL 与录制素材一致。

#### Scenario: 打开导入素材的向导
- **WHEN** 用户从导入素材进入双摄向导
- **THEN** 向导 SHALL 显示两路视频、时长和比赛形式
- **AND** SHALL NOT 因找不到同步录制会话而报错

#### Scenario: 同步未确认
- **WHEN** 导入素材还没有完成人工同步确认
- **THEN** 向导 SHALL 显示同步未就绪，并提供进入同步锚点工作台的入口
- **AND** SHALL NOT 允许开始双摄分析

#### Scenario: 创建分析任务
- **WHEN** 同步、标定、朝向都已就绪，用户开始分析
- **THEN** multiview 任务 metadata SHALL 包含该 take_id 作为 `capture_take_id`
- **AND** 任务 SHALL 经过与录制素材相同的 preflight

#### Scenario: 同步有效区间与标定校验不放宽
- **WHEN** 导入素材的某个时刻落在同步有效区间之外，或某机位所选场景标定不属于该路视频
- **THEN** 系统 SHALL 与录制素材一样把区间外时刻标为 unavailable，并拒绝不匹配的标定

#### Scenario: 录制素材不受影响
- **WHEN** 用户从同步录制素材进入双摄向导
- **THEN** 向导的数据来源和行为 SHALL 与本变更前一致
