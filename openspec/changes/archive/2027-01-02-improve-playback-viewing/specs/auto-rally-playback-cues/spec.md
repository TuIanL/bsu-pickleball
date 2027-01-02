## ADDED Requirements

### Requirement: 进度条标出尚未分析的时间

播放器 SHALL 只提供一条播放进度条。调用方提供本次分析覆盖的时间范围且启用区间配色时，进度条 SHALL 用斜纹标出范围之外的时间，使其区别于已分析的回合与非回合区间，且 MUST NOT 影响拖动定位。

#### Scenario: 只分析了比赛的一部分

- **WHEN** 视频长于本次分析覆盖的时间范围
- **THEN** 范围之外的部分 SHALL 以斜纹显示，其中的回合颜色 SHALL 变淡但仍可辨认
- **AND** 用户 SHALL 仍可拖动到该部分播放

#### Scenario: 没有分析范围信息

- **WHEN** 调用方没有提供分析范围
- **THEN** 进度条 SHALL NOT 显示斜纹
