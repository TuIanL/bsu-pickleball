## ADDED Requirements

### Requirement: 素材历史按同源收拢

Library 列表和工作区 SHALL 共用公共来源投影进行归属。对每个素材，先以合法 `sourceStatus` 与服务端 `sourceAssetRef` 匹配其稳定素材引用，再应用现有任务可见性、状态、结果资格和版本规则。历史、活动任务、结果及报告入口 MUST 共用这一判断，不得回退到顶层或原始 metadata、文件名、路径或机位单字段。

#### Scenario: 异源任务不进入素材历史

- **WHEN** 某任务与其他素材存在关联但来源不等价
- **THEN** 该任务 MUST NOT 出现在当前素材的历史列表中

#### Scenario: 同源任务的多版本

- **WHEN** 同一素材存在多个同源任务版本
- **THEN** 工作区 SHALL 按既有版本选择语义展示
- **AND** 版本切换 MUST NOT 改变来源归属

#### Scenario: 选中任务来源不符

- **WHEN** 用户尝试打开一个来源与当前素材不等价的任务
- **THEN** 系统 MUST 拒绝按本素材展示其结果
- **AND** SHALL 给出可理解的提示，而不是静默展示错误结果

#### Scenario: 冲突的历史任务不归入任一录制

- **WHEN** 历史 Job 的顶层 Session 与 metadata Session 冲突，无法通过服务端重新核验
- **THEN** 后端分别按 Session A、Session B 筛选时 MUST NOT 返回该 Job
- **AND** 前端 Library SHALL 将其视为 `unknown`，不在任一录制素材历史中展示
- **AND** 一般任务列表以及既有权限下按自身 Job ID 读取 SHALL 仍可访问该 Job；历史 payload MUST 保持原样

#### Scenario: 上传素材只接纳明确无录制来源任务

- **WHEN** Library 组装某上传视频的历史任务
- **THEN** 仅 `sourceStatus = upload` 且 `sourceAssetRef` 的上传 Video Registry ID 匹配的任务 SHALL 归入该素材
- **AND** 缺少快照的旧任务 MUST NOT 因没有 Session 字段而推断为上传任务

#### Scenario: 活动任务和结果报告使用相同素材归属

- **WHEN** 同一素材的列表与直接进入的工作区同时读到同源、异源及 unknown 任务，且其运行状态和更新时间不同
- **THEN** 卡片、工作区历史和进度 SHALL 只用同源任务选择活动任务，并依原有结果资格选择主结果或报告
- **AND** 异源或 unknown 任务 MUST NOT 被选为该素材的活动任务、主结果或报告；同源现有可用结果及双摄 Parent/A/B 展示规则 SHALL 保持

#### Scenario: 内容相同的两个上传素材仍保持各自历史

- **WHEN** Video A 与 B 的字节内容和 `plan_hash` 相同但 Registry ID 不同，且各自拥有 Modular Job
- **THEN** 每个 Job SHALL 仅出现在匹配其上传 Registry ID 的素材历史中
- **AND** 已共享计算产物 MUST NOT 令任何任务跨素材显示

## MODIFIED Requirements

### Requirement: selected Job 必须通过素材归属校验

工作区 SHALL 仅允许将公共投影确认属于当前 LibraryItem 的公开 Job 解析为 selected Job。未知归属、跨素材 Job、internal child、不存在或已删除的 Job MUST NOT 用于加载素材结果或报告。

#### Scenario: URL 指向其他素材的 Job
- **WHEN** analysisJob 指向一个存在但不属于当前 LibraryItem 的 Job
- **THEN** 工作区 SHALL 拒绝将其解析为 selected Job
- **AND** SHALL 回退到当前素材的 primary result 或无结果态
- **AND** SHALL NOT 请求该跨素材 Job 的报告或 artifact

#### Scenario: URL 指向 internal child
- **WHEN** analysisJob 指向 multiview Parent 的 internal source child
- **THEN** 工作区 SHALL 将该选择视为无效
- **AND** 历史版本选择器 SHALL NOT 列出该 internal child

#### Scenario: 选中任务被删除
- **WHEN** 当前 selected Job 被删除或刷新后已无法解析
- **THEN** 工作区 SHALL 定向重投影当前素材
- **AND** SHALL 回退到最新 completed 结果或无结果态
- **AND** SHALL 以 replace 语义清理失效 analysisJob

#### Scenario: URL 指向来源未知的 Job

- **WHEN** 工作区 URL 的 `analysisJob` 指向可按自身 Job ID 读取但来源归属未知的任务
- **THEN** 工作区 SHALL 拒绝将其解析为当前素材的 selected Job，并回退到有效主结果或无结果态
- **AND** MUST NOT 代表当前素材请求其报告或 artifact；原 Job 的独立读取权限 SHALL 保留
