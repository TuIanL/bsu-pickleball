## Why

v1.0 的默认入口和分析任务创建路径仍可能展示旧演示内容或生成无来源的样例任务，容易让用户把演示结果当成真实分析。球路与多摄观测仍有使用价值，但需要明确标识实验/诊断状态；暂不可用的报告模块也不应以固定模板占位。

## What Changes

- 将 `/`、`/training` 和 `/hardware` 收敛到 `/library`，并移除指向训练页和旧首页的入口。
- 拒绝没有真实来源的分析任务；删除前端 `useDemoFallback` 本地任务兜底，同时保留历史 demo 任务的服务端读取能力。
- 为球路入口与页面标注“实验”，为多摄观测入口与页面标注“诊断”，并将入口归入技术详情。
- 从真实报告移除固定动作诊断、固定推荐练习和移动数据完整度评分，列表为空时不渲染对应卡片。
- 移除真实报告和分析页中跳转到 `/training` 的按钮。

## Capabilities

### New Capabilities
- `demo-and-experimental-visibility`: v1.0 的演示兜底退出策略、不可用页面路由、实验/诊断标识及真实报告模块可见性。

### Modified Capabilities
- `hardware-fusion-preview`: 移除 v1.0 不可达的独立硬件融合预览页要求。
- `legacy-analysis-workflow-consolidation`: 无来源请求必须失败，不能创建离线 demo Job。
- `video-analysis-job-flow`: 只创建有真实来源的 Job，API 失败不得回退到本地 demo Job。
- `pose-estimation-engine`: 姿态引擎契约不再要求保留 demo Job 行为。
- `interactive-performance-report`: 网站默认入口改为比赛库，不再要求首页显示 demo 比赛概览。
- `report-detail-pages`: 保留报告内的练习建议，但不导航到已隐藏的 `/training` 页面。

## Impact

影响 `src/app` 路由与 `AppRouter`、报告和分析页面、`analysisClient`、`pipelineReportAdapter`、后端 `mock_analysis` / `job_orchestration` / `real_report_builder`，以及前后端相关测试和 OpenSpec 规格。不会改变 `/showcase/:id`、采集、比赛库、录制、同步标定、计分标定、预录导入或设备管理。
