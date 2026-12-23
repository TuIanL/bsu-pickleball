## ADDED Requirements
### Requirement: 引导期双候选互证
联合关联 SHALL 仅允许稳定、唯一、双方与预测均在原门内且预测不确定度低的两机位候选恢复最近一秒内见过的已有身份。
#### Scenario: 端位或歧义限制
- **WHEN** 候选在边线外、未满足 admission、有近邻竞争或将违反端容量
- **THEN** 禁止以互证恢复
#### Scenario: 锚点前单路冲突
- **WHEN** 最终融合含未通过核验且与链冲突的视角
- **THEN** 从融合排除该视角并计数，包含离线精修，核验不得依赖 debug
