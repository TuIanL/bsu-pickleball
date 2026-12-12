## ADDED Requirements

### Requirement: 来源不可证的历史任务保持可读

系统 SHALL 保证来源不可证明或缺失来源的历史分析任务继续可读、可追溯、可删除。

一般任务列表 MUST 保持任务可见及既有访问和操作权限。系统 MUST NOT 因缺少来源而隐藏、报错、回填或改写历史记录；正式素材分组以公共来源投影为准。

任务的来源展示 SHALL 区分「已核实来源」「来源未知」「无来源（普通上传）」三种状态；无法确定时 MUST 显示为未知，而不是猜测为某一录制。

#### Scenario: 历史任务缺少来源字段

- **WHEN** 任务列表加载包含缺失来源字段的历史任务
- **THEN** 列表 SHALL 正常渲染文件、状态与时间
- **AND** SHALL 隐藏来源专属控件而不是抛出异常

#### Scenario: 不回填历史来源

- **WHEN** 系统读取到来源未知的历史任务
- **THEN** MUST NOT 为其写入或推断来源
- **AND** 该任务 MUST NOT 被声明了录制来源的新请求复用

#### Scenario: 三种来源状态可区分

- **WHEN** 任务分别具有已核实来源、未知来源、无来源（普通上传）
- **THEN** 界面 SHALL 能区分这三种状态
- **AND** MUST NOT 把未知显示为某个具体录制

#### Scenario: 安全来源状态投影

- **WHEN** 客户端读取含已核实录制、明确普通上传或来源不可证任务的公开摘要
- **THEN** 摘要 SHALL 分别提供 `verified_recording`、`upload` 或 `unknown`
- **AND** MUST NOT 返回完整 `recordingSourceSnapshot`、绝对路径或可信存储根

#### Scenario: 缺少来源快照的历史任务默认为未知

- **WHEN** 历史 Job 没有 `recordingSourceSnapshot` 且没有可证明的历史录制或普通上传来源
- **THEN** 摘要 SHALL 返回 `sourceStatus = unknown`
- **AND** MUST NOT 将其转换为 `upload` 或某一录制来源

### Requirement: 公共分析任务来源使用显式安全投影

服务端 MUST 通过公共任务摘要返回 `sourceStatus` 和可空 `sourceAssetRef`。所有响应分支 MUST 经显式公共投影。请求数据、客户端提供的内部字段或原始历史 metadata MUST NOT 决定信任状态。HTTP Schema 和响应均 MUST NOT 包含内部记录、完整来源快照、内部定位字段或绝对路径。

#### Scenario: 公共录制投影由核验结果生成

- **WHEN** 服务端根据合法内部快照或重新核验完整一致的历史声明，确认 Session、Video、可核实 Take 和适用绑定，并证明任务属于一个当前录制素材
- **THEN** 摘要 SHALL 返回 `sourceStatus=verified_recording` 和规范化 `sourceAssetRef={kind: recording|sync_recording, sourceId: Session ID}`
- **AND** `recordingSessionId` SHALL 只提供该规范化 ID；Take 或机位字段只有经过核验且允许公开时才展示

#### Scenario: 公共上传投影按登记 Video 身份生成

- **WHEN** 服务端确认任务属于普通上传，且该任务的规范化 Video Registry ID 可用
- **THEN** 摘要 SHALL 返回 `sourceStatus=upload`、`sourceAssetRef={kind: upload, sourceId: Video Registry ID}` 与空 `recordingSessionId`
- **AND** 不得凭媒体内容摘要、计算计划哈希或相同路径赋予其他上传素材的引用

#### Scenario: 未知来源及无登记上传的公共投影

- **WHEN** 历史声明冲突、缺失且无法证明、或历史来源登记暂不可访问
- **THEN** 摘要 SHALL 返回 `sourceStatus=unknown`，`sourceAssetRef` 与 `recordingSessionId` 为空
- **AND** 保留的一般 metadata 不得被消费者解释为正式归属；对明确普通上传但当前无登记 Video 身份的兼容任务，可显示上传状态，素材引用 MUST 为空

#### Scenario: 公共入口共享投影且不泄露内部字段

- **WHEN** 公开创建、列表、详情/进度、取消、结果摘要回退、报告、Modular 恢复或其他公开接口直接或嵌套返回任务数据
- **THEN** 所有摘要 SHALL 使用相同的安全投影和字段白名单；报告和清单无需返回摘要时 SHALL 保持各自受控公共结构
- **AND** 完整业务来源快照、内部可信定位记录和内部绝对路径 MUST NOT 出现在任何响应层级（包括 metadata、诊断、报告和错误详情）

#### Scenario: 客户端伪造公共或内部来源字段

- **WHEN** HTTP 请求尝试提供来源快照、可信产物定位、`sourceStatus` 或 `sourceAssetRef`
- **THEN** 这些输入 MUST NOT 授予信任、改变服务端来源归属或被持久化为内部记录字段
- **AND** 归属仅以现有请求契约允许的声明完成服务端核验后生成

#### Scenario: 旧响应缺少公共投影时保守展示

- **WHEN** 前端连接尚未提供 `sourceStatus` 或 `sourceAssetRef` 的旧服务，或接收状态与引用不一致的摘要
- **THEN** 前端 SHALL 在一般列表保留任务，并按来源不可证处理素材归属
- **AND** MUST NOT 回退到顶层 Session、metadata、Take 或 Video 单字段认领素材

#### Scenario: 未知任务通过 Job ID 读取

- **WHEN** 调用方有既有权限并直接按自身 Job ID 访问一个来源未知的任务
- **THEN** 系统 SHALL 正常提供任务详情、实际进度及原有可读的结果或报告
- **AND** MUST NOT 因来源状态为 unknown 将其误报为不存在、将其挂入任一素材或改变现有产物可用性语义

## MODIFIED Requirements

### Requirement: Analysis task list filters by recording session

按录制 Session 过滤的任务查询 MUST 使用公共来源投影的同一服务端归属判定；默认仅返回该 Session 的公开任务，双摄协同分析只返回 Parent。原始 Session/Take 字段命中不可直接用于归属。既有诊断模式仍按其可见性契约运行。

#### Scenario: 录制卡片查询 Parent

- **WHEN** 录制卡片请求 `GET /api/analysis/jobs?recording_session_id=<sid>`
- **THEN** 返回结果 SHALL 只含经服务端核实为该 Session 的公开 Parent 任务；独立公开单摄任务保留既有可见性
- **AND** internal child SHALL NOT 混入

#### Scenario: 冲突任务不进入任一 Session 的列表

- **WHEN** 历史任务顶层 Session 为 A、metadata Session 为 B，调用方分别筛选 A 与 B
- **THEN** 两个 Session 结果均 MUST NOT 包含该任务
- **AND** 一般列表与该任务自身详情 SHALL 返回同一 unknown 投影；原记录 MUST NOT 被自动改写

### Requirement: 双摄录制派生任务归属一致性

双摄录制卡片 SHALL 仅使用服务端公共来源投影为该素材筛选公开 Job，再应用现有 Parent/A/B 分组。正式来源归属 MUST 与后端 Session 列表一致。

#### Scenario: 任务通过 recording session 归属

- **WHEN** 服务端核实公开任务的 Session 和实际输入属于该双摄会话，并投影匹配的 `sourceAssetRef`
- **THEN** 前端 SHALL 将任务展示在该双摄录制卡片的分析任务区域
- **AND** 前端 SHALL 将任务从上传任务 Tab 中排除

#### Scenario: 任务通过 capture take 归属

- **WHEN** 历史公开任务缺少 Session 声明，但服务端通过其持久化 Take 声明重新核实一致的 Session、Video 和所需多视角登记，并投影匹配的 `sourceAssetRef`
- **THEN** 前端 SHALL 将任务展示在该双摄录制卡片的分析任务区域
- **AND** 前端 SHALL 将任务从上传任务 Tab 中排除

#### Scenario: 任务不属于任何双摄会话

- **WHEN** 服务端未能为公开任务核实相应双摄业务归属
- **THEN** 任务 SHALL 在一般任务列表保留；只有 `sourceStatus=upload` 的任务可进入普通上传归属
- **AND** SHALL NOT 将任务错误挂载到任一双摄录制卡片
