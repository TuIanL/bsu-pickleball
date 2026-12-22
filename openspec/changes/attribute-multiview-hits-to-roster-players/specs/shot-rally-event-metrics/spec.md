## ADDED Requirements
### Requirement: 联合个人击球统计起点
系统 SHALL 保留回合外的 Shot。有回合划分时，个人与队伍击球指标仅使用回合内的 confirmed 归属。
#### Scenario: 准备阶段
- **WHEN** 首回合前击球来源可确认
- **THEN** 保留事件，但排除个人计数及派生指标
#### Scenario: 回合间歇
- **WHEN** 两个回合之间的拿球、捡球或回传来源可确认
- **THEN** 保留归属，但排除个人与队伍击球计数，按球员筛选落点时也不显示
