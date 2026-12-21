# demo-and-experimental-visibility Specification

## Purpose
TBD - created by archiving change hide-demo-and-experimental-modules. Update Purpose after archive.
## Requirements
### Requirement: v1.0 入口隐藏指定演示页面

网站根路径 SHALL 进入比赛库；训练页与硬件页在 v1.0 SHALL 不可达。应用内 SHALL NOT 保留指向旧首页、训练页或硬件页的入口。

#### Scenario: 用户打开网站根路径

- **WHEN** 用户访问 `/`
- **THEN** 页面 SHALL 显示比赛库并将地址规范化为 `/library`

#### Scenario: 用户直接访问已隐藏页面

- **WHEN** 用户访问 `/training` 或 `/hardware`
- **THEN** 系统 SHALL 使用 replace 导航到 `/library`

#### Scenario: 用户访问不带任务的分析页或报告页

- **WHEN** 用户访问 `/vision` 或 `/reports/<类型>`（路径中没有任务 ID）
- **THEN** 系统 SHALL 使用 replace 导航到 `/library`
- **AND** SHALL NOT 渲染样例报告

#### Scenario: 页面显示演示入口

- **WHEN** 用户查看任务列表、新建分析页或错误状态页
- **THEN** 页面 SHALL NOT 提供「查看演示」类入口

#### Scenario: 页面显示跳转入口

- **WHEN** 用户查看报告页或分析页中的相关按钮
- **THEN** 页面 SHALL NOT 提供跳转到 `/training` 的入口

### Requirement: 分析任务必须关联真实来源

分析任务创建 SHALL 只接受已验证的视频、录制会话、capture take、预录导入或有效的 `modular_v1` source；无真实来源的创建请求 SHALL 返回 4xx 中文错误，并 SHALL NOT 生成 demo Job 或样例报告。后端 SHALL 保持已持久化历史 demo Job 的读取能力。

#### Scenario: 创建请求没有任何真实来源

- **WHEN** 请求没有 `videoId`、有效来源登记、录制会话、capture take 或可解析的模块 source
- **THEN** 后端 SHALL 返回 4xx 和中文错误信息
- **AND** SHALL NOT 创建已完成的 demo Job 或样例报告

#### Scenario: 录制与预录来源创建任务

- **WHEN** 请求携带有效的录制会话、capture take 或预录导入来源
- **THEN** 后端 SHALL 按来源校验结果创建真实分析任务
- **AND** Job SHALL NOT 被标记为 `analysisMode="demo"`

#### Scenario: 双摄 capture take 创建任务

- **WHEN** 请求携带有效的双摄 capture take 及其注册视图
- **THEN** 后端 SHALL 创建带真实来源的 Parent 和 per-view Child
- **AND** 不得因 Parent 缺少单一 `videoId` 而拒绝或误标为 demo

#### Scenario: 模块任务创建

- **WHEN** 有效的 `modular_v1` 请求通过 Planner 与 source validation
- **THEN** 后端 SHALL 创建模块任务并保留真实来源
- **AND** 无效 source SHALL 以结构化错误失败，不得回退成 demo

#### Scenario: 真实任务请求失败

- **WHEN** 查询真实 Job、报告或结果接口失败
- **THEN** 前端 SHALL 显示错误或不可用状态
- **AND** SHALL NOT 用 `localStorage` 中的 demo Job、报告或结果替代 API 响应

#### Scenario: 历史 demo Job 仍可读取

- **WHEN** 服务端已有历史 demo Job 且其报告仍可读取
- **THEN** 前端 SHALL 展示服务端返回的 Job 与报告
- **AND** 不需要从浏览器本地 demo Job 存储恢复

### Requirement: 实验球路与诊断多摄入口有明确标记

球路页面 SHALL 保留并在入口与页面标题区域显示“实验”标记。多摄观测页面 SHALL 保留，入口 SHALL 归入“技术详情”，并在入口与页面标题区域显示“诊断”标记。

#### Scenario: 用户从视频分析进入球路

- **WHEN** Vision 页显示球路入口或用户打开 `/analysis/:id/trajectory`
- **THEN** 入口与页面标题区域 SHALL 显示明显的“实验”标记

#### Scenario: 用户从视频分析进入多摄观测

- **WHEN** 完成的 multiview 任务显示多摄观测入口
- **THEN** 入口 SHALL 标为“技术详情”并显示“诊断”标记
- **AND** SHALL 继续打开 `/analysis/:id/multiview`

#### Scenario: 用户查看多摄观测页面

- **WHEN** 用户打开 `/analysis/:id/multiview`
- **THEN** 页面标题区域 SHALL 显示“诊断”标记

### Requirement: 真实报告隐藏固定占位内容

真实报告 SHALL NOT 输出固定的不可用动作诊断、固定练习模板或以轨迹点数量计算的移动数据完整度评分。相应数据列表为空时，前端 SHALL 隐藏整张对应卡片。

#### Scenario: 真实报告没有动作诊断

- **WHEN** 真实 pipeline 只提供固定的 `mvp-limited-diagnosis` 占位条目
- **THEN** 后端 SHALL 不把该条目写入报告
- **AND** 前端 SHALL 不显示动作诊断空卡片

#### Scenario: 真实报告没有练习建议

- **WHEN** 真实报告没有 evidence-backed drill recommendation
- **THEN** 报告 SHALL 不包含固定的“场地覆盖与回位节奏”模板
- **AND** 前端 SHALL 不渲染空的推荐练习卡片

#### Scenario: 真实报告没有评分来源

- **WHEN** 报告只有轨迹数量且没有权威技能评分
- **THEN** 报告 SHALL 不输出“移动数据完整度”或由轨迹数量换算的评分
- **AND** 前端 SHALL 不显示该评分项

