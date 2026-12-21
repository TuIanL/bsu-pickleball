## MODIFIED Requirements

### Requirement: Report-first entry experience

系统 SHALL 以比赛库作为默认入口。用户 SHALL 通过选中的比赛工作区进入对应的视觉分析和报告详情页，不再通过已退役的演示首页进入。

#### Scenario: 用户在桌面端打开网站

- **WHEN** 用户在桌面视口中打开网站
- **THEN** 首屏 SHALL 以比赛库作为默认目的地
- **AND** 用户 SHALL 仍可从选中的比赛工作区进入已完成分析

#### Scenario: 用户在移动端打开网站

- **WHEN** 用户在移动视口中打开网站
- **THEN** 比赛库 SHALL 仍是默认目的地，并保持纵向布局、文字不重叠且无横向滚动

