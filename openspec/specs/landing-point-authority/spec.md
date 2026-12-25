# landing-point-authority Specification

## Purpose

定义落点的权威来源：以 reference-view bounce 作为最高可信正式指标，且 bounce 事件权威不重写检测器输出。

## Requirements

### Requirement: 落点权威来源定义（reference-view bounce）
系统 SHALL 在双摄主链中以两个机位共同判定的 bounce 作为落地事件权威来源，并由地面单应产出落点（不得从 3D 曲线与 `z=0` 交点倒推）。任一机位缺少可用球场单应时，系统 SHALL 退回单机位 `BounceDetector`，并在 diagnostics 的 `bounce_method` 中记录所用规则。

#### Scenario: 双视角落点融合
- **WHEN** 两个机位都看到同一次落地
- **THEN** 系统 SHALL 只发布一个 bounce，落点为两个机位地面投影的平均
- **AND** `court_coordinate_source` SHALL 为 `dual_view_ground_average`

#### Scenario: 仅 reference 可用
- **WHEN** 只有 reference 机位看到落地
- **THEN** 系统 SHALL 按「仅一个机位可用」处理，用 reference 机位的地面单应产出落点

#### Scenario: 仅一个机位可用
- **WHEN** 只有一个机位看到落地，且另一个机位没有在同一时刻明确看到击球
- **THEN** 系统 SHALL 用该机位的地面单应产出落点
- **AND** `court_coordinate_source` SHALL 为 `calibrated_ground_homography`

#### Scenario: 均无 evidence
- **WHEN** 两个机位都没有看到落地
- **THEN** 系统 SHALL NOT 发布 bounce

#### Scenario: 不依赖 3D 曲线
- **WHEN** 系统确认 bounce 时刻
- **THEN** 落点 SHALL 由地面 Homography 直接得到
- **AND** SHALL NOT 通过求解"3D 曲线与 z=0 交点"得到

### Requirement: 落点为最高可信正式指标
系统 SHALL 将落点定义为最高可信度正式指标，即使三维球路或球速不可用，落点仍应可用。

#### Scenario: 三维不足不影响落点
- **WHEN** 某次分析 3D 重构不足或球速 unavailable
- **THEN** 落点 `landing_point` SHALL 仍为 available
- **AND** 落点 SHALL 作为"双方落区/距底线距离"等高价值输出的来源

### Requirement: bounce 事件权威不重写检测器
系统 SHALL 用球速折点判定落地：球原本向下，竖直速度突然减小或反弹，且水平速度基本不变。速度 SHALL 按球场单应换算为英尺/秒，使球场远近两端使用同一套门槛。

#### Scenario: 复用现有检测
- **WHEN** 任一机位缺少可用球场单应
- **THEN** 系统 SHALL 复用现有单机位 `BounceDetector` 的事件及其时间戳

#### Scenario: 落地后立刻击球
- **WHEN** 球落地后约 0.1 秒被击打
- **THEN** 系统 SHALL 仍能识别这次落地

#### Scenario: 飞行最高点
- **WHEN** 球只是经过飞行最高点
- **THEN** 系统 SHALL NOT 将其判为落地

#### Scenario: 另一机位看到击球
- **WHEN** 只有一个机位的轨迹像落地，而另一个机位在 0.05 秒内明确看到击球
- **THEN** 系统 SHALL NOT 发布 bounce
