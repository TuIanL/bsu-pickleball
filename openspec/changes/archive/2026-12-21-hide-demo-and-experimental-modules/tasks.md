## 1. 路由与入口

- [x] 1.1 将 `/`、`/training` 与 `/hardware` 解析并替换到 `/library`，并让 `AppRouter` 默认展示比赛库
- [x] 1.2 移除旧首页、训练页与硬件页的应用内入口和路由分支
- [x] 1.3 移除报告页、推荐练习和 Vision 关键片段中指向 `/training` 的跳转
- [x] 1.4 补齐根路径/旧路径重定向及报告页、分析页无训练跳转的前端测试

## 2. 客户端 demo 兜底

- [x] 2.1 从 `analysisClient` 删除本地 demo Job 创建、读取、列表、删除与请求失败兜底
- [x] 2.2 移除 `pipelineReportAdapter` 的 demo 默认 fallback，并调整依赖该兜底的测试

## 3. 后端来源校验

- [x] 3.1 拒绝没有真实来源的任务创建请求，并防止 source-backed Job 被误标为 demo
- [x] 3.2 保持录制、capture take 双摄、预录导入与 `modular_v1` 的真实任务创建路径
- [x] 3.3 更新后端 demo 任务测试为显式提供来源或断言请求被拒绝，并覆盖历史 demo 报告读取

## 4. 真实报告内容

- [x] 4.1 从真实报告构建器和 pipeline adapter 移除固定动作诊断、练习模板和移动数据完整度评分
- [x] 4.2 空诊断和空练习列表时隐藏整个对应卡片
- [x] 4.3 增补真实报告 payload 与前端空列表渲染测试

## 5. 实验与诊断标记

- [x] 5.1 为球路入口和页面标题增加“实验”标记
- [x] 5.2 将多摄观测入口归入“技术详情”，并为入口和页面标题增加“诊断”标记
- [x] 5.3 增补球路入口、球路页面和多摄观测入口/页面的前端测试

## 5A. 验收补充（Claude）

- [x] 5A.1 `/vision` 与 `/reports/<类型>` 不带任务时重定向到 `/library`，不再渲染样例报告
- [x] 5A.2 移除任务列表、新建分析页、错误状态页的「查看演示」按钮

## 6. 验证与交付

- [x] 6.1 通过 OpenSpec 变更和全量 strict validation
- [x] 6.2 通过前端 lint、TypeScript、Vitest、后端 pytest 与 Ruff
- [x] 6.3 在指定分支创建中文 conventional commits，并 push 该分支
