## Context

v1.0 的入口仍把 `/` 解析为旧的 `LandingPage`；`/training` 与 `/hardware` 仍可直接访问。分析任务链路分为 legacy 单路、multiview Parent/Child 和 `modular_v1` 三种创建路径，只有 legacy 单路无视频时会落入 `analysisMode="demo"` 的已完成样例 Job。前端另有基于 `localStorage` 的 demo Job 兜底。真实报告构建器与 `pipelineReportAdapter` 还会写入固定动作诊断、练习模板和由轨迹数量换算的评分。

### 真实来源路径审查

- 单路上传以 `videoId` 为真实输入。单机位录制请求通过 `recording_source_service` 校验录制会话、CaptureTake、Video Registry 与归属；录制停止后的内部请求携带 `videoId` 和 `TrustedRecordingSource`，可按已验证来源正常创建。没有匹配视频时会报来源错误，不会创建 demo Job；只有缺少视频与任何受信录制来源的普通 legacy 请求才会到达原有 demo 分支。
- 双摄 capture take 在 `create_analysis_job` 中先进入 multiview 分支，完成 preflight 后由参考视图 `videoId` 建立真实 Parent，并以每个视图的 `videoId` / `calibrationId` 建立 Child；同步或来源校验失败时请求返回错误，不落入单路 demo 分支。
- 预录导入通过受管 CaptureTake 清单验证 `cam_1`、`cam_2` 视频，再进入单路或 multiview 来源路径；未能证明来源归属时拒绝提交。
- `modular_v1` 在 demo 分支之前交给 `analysis_runtime.service.submit`。Planner 与 source binding 验证来源，创建的 Job 明确写入 `analysisMode="real"`；找不到来源时抛出结构化错误。
- `job_orchestration.JobStore.create_job` 也可由 multiview Parent/Child 路径调用。Parent 带参考视图 `videoId` / `calibrationId` 和 source snapshot；Child 带视图的视频和标定。来源校验在调用 `JobStore` 前完成，`JobStore` 再要求请求、source snapshot 或 registration 至少有一项来源标识；Job 初始化不再把缺少单摄 ID 的任务分类为 demo。
- 需要拒绝的是普通 legacy 创建请求在来源归一化/校验后仍没有视频或受信录制来源，并会命中旧 demo 分支的情况。响应使用 HTTP 400 与中文错误信息。历史 demo Job 继续由既有报告读取路径解码；不迁移、不重写历史数据，也保留 `build_demo_report` 供历史记录读取。

## Goals / Non-Goals

**Goals:**

- 让网站根路径显示比赛库，直接访问 `/training` 与 `/hardware` 也重定向到比赛库。
- 让没有真实来源的分析创建失败；让上传、录制、双摄 take、预录导入和 `modular_v1` 来源继续走各自的已验证路径。
- 删除前端服务失败时的本地 demo Job 兜底，并保留服务端历史 demo Job 可读。
- 使实验球路和诊断多摄观测在入口及页面标题处有明确标记。
- 移除真实报告中的固定占位条目，且当诊断或练习列表为空时隐藏整个对应卡片。
- 移除指向 `/training` 的报告和分析按钮。

**Non-Goals:**

- 不改动 `/showcase/:id`、采集、比赛库、录制、同步标定、计分标定、预录导入、设备管理或 `reportActions`。
- 不删除或迁移历史 demo Job，不删除硬件/训练页面源码，不改动外接盘或正式数据目录。
- 不移除独立演示数据组件、Demo Adapter 或 `source === "demo"` 的显示规则；它们仍服务于保留的历史/显式 demo 数据来源。

## Decisions

### 路由在解析层收敛，地址栏用 replaceState 规范化

`parseLocation` 将 `/`、`/training` 与 `/hardware` 解析为 `/library` 的 Library 路由；`App` 在首次加载时把非 canonical 的地址用 `replaceState` 改成 `/library`。`AppRouter` 的 `landing` / 默认分支回到 `LibraryPage`，并移除训练和硬件页的可达分支。这样直接输入旧路径与页面内导航使用同一行为，浏览器历史不会增加无意义条目。

### 后端在唯一 demo 创建分支 fail closed

保留 legacy 上传、录制、multiview 和 modular 的来源解析顺序；在 `mock_analysis.create_analysis_job` 的无来源分支返回 `recording_source_required`，由既有 API 错误映射返回 400 和中文说明。`JobStore.create_job` 依据校验后的 source/registration 与来源字段分类任务，不再用缺少 ID 自动推断为 demo；`analysis_signature` 也不再把无 ID 配置描述为 demo。既有 demo Job 的读取与报告反序列化不变。

### 删除客户端 demo Job 存储兜底，不改服务端历史读取

移除 `buildMockJob`、`getStoredJobSummaries`、`getStoredDemoJob(s)` 及创建、列表、删除、报告和结果请求中的 demo 兜底分支与 `useDemoFallback` 选项。请求失败仍返回真实 API 错误；最近 Job 的导航记录保留。服务端能返回的历史 demo Job 仍按原 payload 展示。

### 真实报告只投影当前可用内容

`real_report_builder` 不再输出固定诊断、固定推荐练习和移动数据完整度分数；`pipelineReportAdapter` 不再合成同类条目。诊断与推荐练习卡片在没有内容时不渲染。其他来源的合法诊断/练习仍照 payload 展示。现有 `reportActions` 保持原样。

### 实验与诊断标签只加在指定入口和页面

球路按钮与球路页标题区域显示“实验”。多摄观测继续保留，Vision 页入口落在“技术详情”，入口和页面标题区域显示“诊断”。不改 `/showcase/:id`。

## Risks / Trade-offs

- [录制或 capture take 任务在请求中暂时没有 `videoId`] → 依据经过验证的 source snapshot、session、take 或 multiview 来源判定；测试覆盖各来源路径，不能只按 `videoId` 拒绝。
- [浏览器中遗留 localStorage demo Job 无法再显示] → 后端持久化的历史 demo Job 仍可读取；本地临时 demo 项不再作为任务数据源。
- [报告页没有真实诊断/推荐练习] → 隐藏整张空卡，不展示固定占位内容；其他真实报告区块继续渲染。

### 主规格冲突检查

已在 `openspec/specs` 中检索包含 `demo`、`演示` 或 `样例` 的要求，并对本次可能受影响的条目作如下处理：

- `hardware-fusion-preview` 的独立硬件预览、模拟传感器、甜区图、融合叙事、替换数据路径和专页 6 条要求均标为 REMOVED。
- `legacy-analysis-workflow-consolidation` 的真实 API 失败要求改为拒绝无来源新 Job，同时保留服务端历史 demo Job 的读取。
- `video-analysis-job-flow` 的 Job 创建与 demo fallback 2 条要求已修改；有效真实来源的原有流程保留，Job 请求失败不再使用本地 demo 数据兜底。
- `pose-estimation-engine` 的 RTMPose 配置要求不再要求保留 demo Job 行为，其余姿态场景完整保留。
- `interactive-performance-report` 的桌面和移动首屏场景改为比赛库入口；独立、显式打开的样例报告与视觉分析路由仍按 B3 保留。
- `report-detail-pages` 的类型化诊断报告与报告到训练桥接要求已完整修改：无诊断证据时隐藏卡片，训练建议保留在报告中但不跳转 `/training`。
- `frontend-analysis-mode-creation` 已要求来源校验且失败不得回退 demo；`player-report-evidence` 已将 demo adapter 限定为 `source === "demo"`；`performance-insights` 已隔离真实报告与 demo 结论。三者与 B1–B3 相容，无需修改。
- `visual-analysis-workspace` 中明确指定的无 Job 演示路由、`analysis-task-management` 中的历史样例任务筛选，以及 `localized-bright-ui` / `api-access-control` 中描述产品演示或本机演示代理的要求不改变本次指定页面或创建路径，继续保留。

## Migration Plan

不做数据库迁移。部署前端和后端后，根路径与两个旧页面路径落到比赛库；新无来源请求返回 400；已落盘的历史 demo Job 继续按服务端报告接口读取。回滚通过回滚本分支提交完成。

## Open Questions

无影响本次实施的待决项。独立 `/vision` 无 Job 页面没有列入已定稿的隐藏路由范围，本次保持其现有行为；`/showcase/:id` 按负责人要求保持不变。
