## MODIFIED Requirements

### Requirement: Analysis job creation

系统 SHALL 仅为经过验证的真实来源创建分析 Job。上传视频、已登记录制、capture take、预录导入及有效 `modular_v1` 来源计划 SHALL 保留各自的来源创建流程。没有真实来源的请求 SHALL 返回客户端错误，且 MUST NOT 创建 demo Job 或样例报告。

#### Scenario: 用户提交有效的视频上传请求

- **WHEN** 用户选择视频并填写所需 metadata 后开始分析
- **THEN** 前端 SHALL 先把视频文件上传到后端视频上传 API，再使用返回的 `videoId` 创建分析 Job
- **AND** 系统 SHALL 导航到分析任务管理页并显示新任务

#### Scenario: 用户提交已标定的后端视频引用

- **WHEN** 用户提交有效的后端视频标识、标定标识和所需 metadata
- **THEN** 后端 SHALL 创建关联该视频和标定的持久化排队 Job
- **AND** SHALL 为 Worker 调度 MVP 分析流水线

#### Scenario: 检测到重复的真实任务请求

- **WHEN** 用户在未请求新分析版本时提交相同视频、标定和分析配置
- **THEN** 后端 SHALL 返回或引用已有的匹配排队、运行中或成功 Job，而不启动重复流水线

#### Scenario: 创建真实上传任务时后端不可用

- **WHEN** 用户提交分析请求，后端无法上传文件或创建 Job
- **THEN** 系统 SHALL 显示可恢复的错误状态并保留已选文件和 metadata
- **AND** SHALL NOT 静默创建成功的 mock Job

#### Scenario: 用户没有真实来源

- **WHEN** 分析请求没有有效视频、录制会话、capture take、预录导入、多摄或 modular 来源
- **THEN** 后端 SHALL 返回带中文错误信息的 4xx 响应
- **AND** SHALL NOT 创建 demo Job 或样例报告

#### Scenario: 录制、capture take 或预录来源有效

- **WHEN** 请求携带已登记的录制会话、已验证的 capture take 或已验证的预录导入
- **THEN** 后端 SHALL 校验来源所有权并创建对应真实来源 Job 或多摄 Parent/Child Jobs
- **AND** Parent 没有单摄标识时 SHALL NOT 仅因此将任务标记为 `analysisMode="demo"`

#### Scenario: Modular 分析来源有效

- **WHEN** `modular_v1` 请求通过 Planner 和来源校验
- **THEN** 后端 SHALL 创建关联已验证来源计划的 modular Job
- **AND** 来源校验失败时 SHALL 返回错误且不得进入 demo fallback

### Requirement: Demo fallback for analysis flow

系统 SHALL 保留已明确指定的独立样例页面；针对具体 Job 的分析请求 SHALL NOT 在后端 Job、报告或结果不可用时使用本地 demo 数据替代。

#### Scenario: 用户直接打开已指定的独立样例页面

- **WHEN** 用户直接打开既有的独立 demo 视觉分析或样例报告路由
- **THEN** 系统 SHALL 继续在无需后端的情况下渲染结构化本地样例数据

#### Scenario: Job 结果无法读取

- **WHEN** 具体 Job 的结果路由无法读取报告数据
- **THEN** 系统 SHALL 显示稳定错误或不可用状态
- **AND** SHALL NOT 使用本地 demo Job、报告或结果替代
