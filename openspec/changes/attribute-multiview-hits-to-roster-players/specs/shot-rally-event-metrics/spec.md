## ADDED Requirements
### Requirement: 联合个人击球统计起点
系统 SHALL 保留首回合前 Shot，个人指标仅使用达到统计起点的 confirmed 归属。
#### Scenario: 准备阶段
- **WHEN** 首回合前击球来源可确认
- **THEN** 保留事件，但排除个人计数及派生指标
