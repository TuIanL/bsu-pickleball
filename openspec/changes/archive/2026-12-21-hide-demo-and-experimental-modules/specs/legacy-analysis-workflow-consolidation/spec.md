## MODIFIED Requirements

### Requirement: 真实 API 失败必须可见

前端 SHALL 区分真实分析任务、历史 demo 任务和真实 API 请求失败，不得把请求失败静默转换为已完成分析。没有真实来源的新建任务 SHALL 被拒绝；已存在的历史 demo Job SHALL 继续可读。

#### Scenario: 真实视频任务请求失败

- **WHEN** 创建任务时携带 `videoId` 且 API 返回网络错误或 HTTP 4xx/5xx
- **THEN** `analysisClient` SHALL 抛出可识别的 API 错误
- **AND** SHALL NOT 创建 `status = completed` 的本地 demo Job

#### Scenario: 没有真实来源时创建任务

- **WHEN** 用户没有真实视频、录制会话、capture take、预录导入或其他已验证来源
- **THEN** 后端 SHALL 返回 4xx 中文错误信息
- **AND** SHALL NOT 创建本地或服务端 demo Job

#### Scenario: 真实任务查询失败

- **WHEN** 查询真实任务、报告或结果接口失败，且 localStorage 只有历史 demo 数据
- **THEN** 页面 SHALL 展示错误或不可用状态
- **AND** SHALL NOT 用无关 demo 报告覆盖真实任务状态

#### Scenario: 历史 demo 任务仍可读取

- **WHEN** 服务端存在已创建的历史 demo 任务
- **THEN** 前端 SHALL 通过真实 API 读取其任务与报告
- **AND** 浏览器 localStorage SHALL NOT 作为服务失败时的任务兜底
