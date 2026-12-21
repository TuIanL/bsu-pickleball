## MODIFIED Requirements

### Requirement: Typed report detail pages

系统 SHALL 为受支持的分析类型提供专门报告页；仅当权威报告包含诊断证据时，才 SHALL 渲染诊断内容。

#### Scenario: 用户打开移动报告

- **WHEN** 用户打开 `/reports/movement`
- **THEN** 系统 SHALL 展示移动或场地覆盖分析、指标、路径或平衡可视化，以及教练可读的解释

#### Scenario: 用户打开含诊断证据的动作诊断报告

- **WHEN** 用户打开 `/reports/diagnosis`，且权威报告包含诊断证据
- **THEN** 系统 SHALL 展示动作诊断证据、严重程度和纠正建议，并在报告内提供相关练习建议

#### Scenario: 用户打开无诊断证据的动作诊断报告

- **WHEN** 用户打开 `/reports/diagnosis`，且报告不含诊断证据
- **THEN** 系统 SHALL 隐藏诊断卡片，不渲染固定的不可用占位或空卡片

#### Scenario: 用户打开已移除的落点报告

- **WHEN** 用户打开 `/reports/landing`
- **THEN** 系统 SHALL 显示稳定的备用状态或重定向到分析详情页，不得将其渲染为当前真实任务的落点分析

### Requirement: Report-to-training bridge

报告详情页 SHALL 在报告内清楚呈现从发现到练习建议的关联，且 MUST NOT 导航到已隐藏的 `/training` 路由。

#### Scenario: 报告指出可训练的弱项

- **WHEN** 报告详情页指出弱项或可改进之处
- **THEN** 系统 SHALL 在报告内展示相关练习建议
- **AND** SHALL NOT 展示导航到 `/training` 的操作
