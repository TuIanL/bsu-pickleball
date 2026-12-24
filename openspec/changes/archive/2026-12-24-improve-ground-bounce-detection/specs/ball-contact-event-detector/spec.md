## MODIFIED Requirements

### Requirement: 击球与弹地候选仲裁
系统 SHALL 通过 `BallEventResolver` 两阶段仲裁解决击球候选与弹地候选的冲突：`prefilter` 为弹地抑制唯一权威，`finalize` 结合球员归属输出最终事件。弹地抑制 SHALL 使用有符号非对称时间窗口。

#### Scenario: 高可信弹地存在时抑制击球
- **WHEN** 弹地由单机位规则判定，候选时间与已确认 bounce 的有符号时间差位于非对称窗口内（bounce 前 0.07 秒内或 bounce 后 0.10 秒内），且 bounce 置信度达标
- **THEN** prefilter SHALL 标记该候选为 `suppressed`
- **AND** 该候选 SHALL 只进入 diagnostics，MUST NOT 生成正式边界事件

#### Scenario: 双机位落地判定的抑制窗口
- **WHEN** 落地由双机位规则判定
- **THEN** 抑制窗口 SHALL 为 bounce 前 0.08 秒、bounce 后 0.045 秒，且不再要求 bounce 置信度
- **AND** 任一机位确认的 bounce SHALL 抑制两个机位的击球候选

#### Scenario: bounce 后超出容差的候选放行
- **WHEN** 候选时间晚于 bounce 超过配置的 after 容差（如 +0.12 秒）
- **THEN** prefilter SHALL NOT 仅凭时间接近抑制该候选
- **AND** 候选 SHALL 进入球员归属阶段，由球员时空证据继续判断

#### Scenario: 最终事件只含确认结果
- **WHEN** prefilter 与 finalize 完成
- **THEN** 正式事件列表 SHALL 只包含 `event_status ∈ {confirmed, ambiguous}` 的击球事件
- **AND** 事件列表 SHALL NOT 包含 `suppressed_by_bounce` 类型的 HIT 事件

#### Scenario: 抑制窗口配置快照
- **WHEN** 系统执行弹地抑制
- **THEN** 配置快照 SHALL 记录 `bounce_suppress_before_sec`、`bounce_suppress_after_sec`、`effective_fps` 与 `frame_stride`
- **AND** 快照 SHALL 写入产物 diagnostics 以便数据集调参
