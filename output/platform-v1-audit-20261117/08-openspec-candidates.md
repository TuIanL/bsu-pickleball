# 建议的首批 OpenSpec Changes 清单

仅为负责人评审的研发建议；下列名称是候选名称，未创建目录、提案或任务，没有Apply/Archive授权。Notion：[10｜OpenSpec能力划分与首批提案索引](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf)。

## 候选范围

| 候选名称 / 优先级 | 现有实现与确切问题/证据 | 最小修改范围与产品影响 | 前置依赖 | 风险与验收标准 | 是否独立Change |
| --- | --- | --- | --- | --- | --- |
| preserve-recording-analysis-lineage / P0 | Library路由传sessionId；NewAnalysisPage.tsx:154-168 full提交漏来源，:443-444 modular有传；libraryAdapter.ts:304-309按session/take匹配；后端mock_analysis.py:280-363不补来源 | 传递并服务端验证已有recording_session_id/take，不改底层存储；可合入来源API失败可见；恢复原素材历史/进度 | PB-027/028评审，保留普通upload兼容 | 低中；跨页→API→持久化→Library集成回归；错误Take拒绝，重算不覆盖旧结果。当前为双端源码确证，未浏览器复现 | 是，首个小修复；复用recording-analysis-bridge、library-analysis-start、recorded-task-grouping |
| adapt-prerecorded-dual-view-import / P0 | VideoService上传/录制共用登记；CaptureTake source仅recording/sync_recording；multiview_coordinator.py:205-220需take/session_dir；前端仅单File；PB-030已存在真实双摄及登记/脚本 | 现有入口补双路配对、来源/幂等预检、Take/Track适配、PTS/同步/标定引用；不建独立媒体服务，不移动源文件；使开发主输入可稳定复用下游 | PB-026双摄范围、PB-030清单、PB-027/028契约，选定候选源 | 中；最小来源枚举调整须评审。重复请求不造重复业务；相同SHA不同slot保留；超出同步域与错标定拒绝；旧Take/JSON兼容 | 是；复用field-sessions、media-fragment-model、analysis-context-contract、multiview-analysis-input-contract |
| inspect-media-references-and-location-aliases / P0 | main既有research_evidence a_ + usages + locations；PB-030多Video ID/失效路径/备份SHA不同；本机backend库151孤儿场次引用、4Job视频登记缺失（含历史fixture） | 自动只读巡检/路径映射与修复预览；保留内容和使用身份，区分离线/跨平台/测试/真缺；只在后续独立授权执行迁移 | PB-030事实分类、PB-027身份与历史兼容 | 中；禁止自动删Job、重建场次、替换备份。输入前后stat/摘要不变；报告可追溯每个异常，不碰真实库 | 是；扩展已有research-evidence-package的通用平台治理用法，先确认现有实现是否足够，不重开已完成PR#5 |
| restore-portable-capture-regressions / P1 | main quality.yml:64-66整文件忽略hybrid/sync；历史e365e00基于外盘，当前hybrid私有项有skip；本轮main193pass/1skip | 分离portable/private/device标记与locator；恢复可移植CI，增加本地受控实拍作业说明与证据模板 | PB-029，测试数据/模型就绪；真实门槛先批准 | 低；ordinary CI须实际运行恢复用例；私有项缺输入显式skip；设备回归不能由mock替代，真实FAIL不改标签 | 是，可独立快速交付；不借此全量重跑训练/推理 |
| clarify-result-availability-and-reviewed-export / P1 | legacy Result/Report、modular manifest/partial均已有；reportCapability.ts:80-90只给completed full报告；正式PDF/CSV导出未见、通用review记录未完整 | 复用结果适配，表达execution/completeness/quality/review四维；按批准最小格式导出来源与限制、追加复核意见 | PB-026用户/报告/格式决定，PB-027/028结果契约，来源关联修复 | 中；不覆盖旧Job和算法结果，不把partial伪装full；失败仍能看允许的产物、导出可重开且回跳同源 | 是；若格式未决先只批准可用性部分。复用analysis-result-publication、analysis-artifact-lineage、report-detail-pages |
| define-minimal-edge-control-contract / 现场后续 | 已有本地Worker/control/外部运行模式；PID存活/绝对路径/Token是本机语义；DEC-008目标尚未实现 | 首先只做节点逻辑身份、dispatch↔job映射、幂等/事件序/回执、版本与locator的最小契约，再另分实施；不选基础设施 | PB-026–029评审、上云范围/离线语义/权限决定、开发闭环 | 高；断网继续本地服务、重连不重复执行、乱序不回退终态、撤权隔离、模型版本可追溯；模拟和实机证据分开 | 是；后续可独立设计Change，不与当前导入修复绑成大重构 |

## 既有 OpenSpec 的地位

本地与main已有 `establish-research-evidence-baseline`、`define-research-clip-contracts`、`deliver-reviewed-research-clip-analysis`、`restore-confirmed-four-player-joint-analysis`、`add-stroke-classification` 等历史Change。本轮只读取，不改勾选状态、Create、Apply、Archive或重新批准。

`establish-research-evidence-baseline` 实现已随PR#5进入main，应复用其真实代码，旧Notion“全部46任务未勾选”属于形成时历史快照，不能代表当前实施事实。研究片段/科研质量提案按DEC-006降为次级；人物算法历史FAIL继续保留，平台流程修复不自动证明其质量达标。候选名称不能因相似历史Change就直接Apply，正式Propose前检查已有capability和历史方案，必要时修订而非重复创建。

审批对象应明确：选哪项、基线SHA、输入资产与窗口、代码/Schema范围、验收E1/E2/E3、数据风险、是否允许写入。报告和Notion关联只是提交评审，不自动授予实现或重大架构批准。
