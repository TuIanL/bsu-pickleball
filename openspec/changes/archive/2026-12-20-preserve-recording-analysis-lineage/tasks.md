> P0-01 GitHub 分支评审整改。任务共 35 项，全部完成。E3 真实录制短窗口已于 2026-12-20 经负责人授权执行并通过，见 `review/e3/evidence.md`。七份 Capability Specs Delta 的实施依据见设计及验收矩阵。

## 1. 来源对象与只读核验层

- [x] 1.1 实现 Take 四态解析（`none` / `unique` / `ambiguous` / `unavailable`）：有界读取（`limit(2)`）判定数量，异常显式转为 `unavailable`，禁止 `.first()` 与 `except: pass`
- [x] 1.2 实现 Session / Video / Take / Track 一致性核验：复用 `SyncAnchorAssetService._registered_inputs`（`sync_anchor_service.py:126`）读出 `slot → video_id`，`capture_tracks.video_id` 为空不计冲突
- [x] 1.3 `[新增]` 单测：零个 / 唯一 / 多个 / 查询抛错四态各一例，并断言空 `video_id` 不构成冲突（原因：T2 要求「多候选与查询异常不得降级为 session-only」，必须由测试固定，不能靠代码审查）
- [x] 1.4 定义内部 `AnalysisJobRecord` 与可空 `recordingSourceSnapshot`、`trustedArtifactLocation`，复用 `analysis_jobs.payload_json`。以显式内部序列化覆盖创建、`get/list/update/save`、`_persist_payload` 与 Worker 读取、认领、运行、终态、重启恢复；历史缺字段由 D-03 解析，历史载荷不回填。补内部记录往返单测与临时 SQLite 持久化回归
- [x] 1.5 实现可信产物定位。存储服务生成 `trustedArtifactLocation`（登记存储 ID + 安全相对键，绑定当前 Job 及经核验的来源，并冻结可重启解析的根槽位与可信卷身份），创建时与记录同写，Worker 与产物解析器都从内部记录读回。顺序为 Take → Session → 服务端 Job 位置；只有缺失可回退，登记卷离线或路径无效/不可信时返回 `location_unavailable`。覆盖安全根约束、合法 session-only、重启、历史受控定位、回滚读取和全部旧写入口隔离；将 Legacy dispatcher 直接使用 metadata 路径的注册分支及报告、结果和运行轨迹读取入口接入同一解析器
- [x] 1.6 `[新增]` 归一化请求顶层与 metadata 的重复来源声明；冲突返回 409，不任选其一；仅一处声明时按契约核验；显式 `capture_take_id` 不存在返回 404 且不得降级为 session-only（原因：新请求此前没有与历史候选相同的双源冲突与 Take 缺失规则）

## 2. 服务端归属核验与错误契约

- [x] 2.1 在 Legacy 单摄接入归属核验；Modular 无 `source_binding` 的单摄复用 `verified_metadata()` 的 `_registered_inputs()` 归属核对，叠加现有四态规则；有权威双摄绑定继续用 `validate_binding()` 与 `take_context()`。内部自动分析单独使用 D-07 的进程内可信上下文
- [x] 2.2 实现错误码矩阵并改造 `routes_analysis.py:238` 的状态映射：400 `recording_source_required` / 404 `recording_source_not_found` / 409 `source_ownership_mismatch` / 503 `recording_source_unavailable`，响应体沿用 `{code, message, details}` 并走 `redact_public_strings`；Modular 先检查绑定、顶层、metadata 的重复声明和显式 Take，再运行 Planner 或校验预览哈希
- [x] 2.3 单测：四类错误各一例，断言不出现 500、不泄漏绝对路径与 `session_dir`；有绑定和无绑定均覆盖显式 Take 404、冲突 409、查询异常 503，保留有效绑定的原有同步错误

## 3. Legacy 与 Modular 候选枚举、复用和版本

- [x] 3.1 新增只读方法 `JobStore.find_all_by_signature()`：一次 `list()` 扫描收集现有签名条件匹配的全部内部记录，不按状态截断；`find_by_signature` 可保留兼容用途，但其首条结果不可用于本 Change 的复用判定
- [x] 3.2 改造 Legacy 单摄及双摄复用：全量签名候选 → 分别验证计算与业务来源等价 → 只保留 `queued`、`running`、`succeeded` → 按 `(createdAt DESC, id DESC)` 选首条。状态仅过滤，不参与排序；禁用 `updated_at`。记录跳过原因且不泄露内部路径；Legacy 新版本跳过去重但从同一合格同源候选集合选择前序，无前序从版本 1 开始
- [x] 3.3 单测：异源首条不能遮挡后续同源候选；多个 queued/running/succeeded 同时合格时按固定时间与 ID 选取，较新 failed/canceled/interrupted 均排除。覆盖更新时间扰动、并列创建时间和重启后重复选择
- [x] 3.4 `[新增]` 单测：所有候选来源不可证 → 新建独立 Job 且不改写旧 Job；签名不等价不复用；普通 Upload 保持无来源行为（原因：Q2=A 的两种情况边界必须可区分，避免被实现成「一律新建」或「一律复用」）
- [x] 3.5 实现历史来源解析和 `source_identity_equivalent()`：读取可信 `recordingSourceSnapshot`，缺失时交叉核验旧声明。先核验 Session/Take/Video/Track，再由登记唯一确定 canonical slot，形成规范业务身份后计算 `fingerprint`。省略 slot 无唯一事实时保留未指定，禁止默认 `cam_1`；`provenance`、`declaredBy` 仅作审计
- [x] 3.6 单测：历史来源重核验成功、冲突、缺失及不可访问；机位省略与显式声明由登记唯一归一时 fingerprint 与身份等价一致，无法唯一归一时不伪造默认机位。排除真实身份冲突，审计字段差异不改变身份
- [x] 3.7 `analysis_runtime.service.submit` 从核验路径构造 `AnalysisJobRecord`，`ArtifactStore.submit` 在既有事务读写完整内部记录，枚举同 `plan_hash` 候选后复用或选择同源 `previousJobId`。Upload 以同一 Video Registry ID 判业务等价，缺 ID 的既有 CLI 路径可创建独立任务但不复用或串版本。不得把业务快照加入 `plan_hash` 或节点缓存键
- [x] 3.8 Modular 回归：同计划同源、异源、新版本前序、并发与事务失败、跨 Video ID 同字节碰撞及按既有计算合同共享不可变节点。验证内部快照在事务中可读、同 ID 仍复用、异 ID 版本关系独立

## 4. 内部自动分析可信入口

- [x] 4.1 定义进程内 `TrustedRecordingSource`（frozen dataclass）与创建入口 keyword-only 参数 `trusted_source`，确认不出现在 `AnalysisJobCreate` 或任何 HTTP schema
- [x] 4.2 改造 `SessionService.stop_session` / `_trigger_analysis`（`session_service.py:396`、`:835`）：构造可信上下文、补齐 metadata 的 `recording_session_id`，保持停录顺序与 `rally_context_enabled` 门控
- [x] 4.3 `[新增]` 单测：被停止 Session 的最终快照尚未落盘时仍能创建任务；创建抛错时录制仍 completed、`auto_analysis_job_id=None`、Session 落盘与 `write_capture_metadata` 均完成（原因：T4 要求「自动分析失败不得破坏停录」，既有 `try/except` 语义必须锁死）
- [x] 4.4 单测及 API 契约回归：从顶层或 metadata 伪造内部快照、位置或公开状态/素材引用都不能获得信任；覆盖 Take/Track 冲突时不创建，以及 `rally_context_enabled` 开/关两条分支

## 5. camera_slot 单摄/双摄语义

- [x] 5.1 保持单摄 `camera_slot` 可省略，兼容字段保留省略语义。规范身份仅在登记能唯一核实机位时派生 canonical slot，不写入默认视图；显式 slot 对应 Video 不一致时拒绝，非法值仍由 `Literal` 返回 422
- [x] 5.2 双摄来源快照保存既有 `validate_binding` 核验通过的完整 `(video_id, slot, camera_id)` 集合；不改绑定逻辑，并保留 scene 标定 provenance 与 `referenceViewId` 校验
- [x] 5.3 `[新增]` 单测：仅凭 `camera_slot="cam_1"` 无法通过来源核验（默认视图标识不得当作来源身份），并覆盖双摄 slot 与实际绑定不一致时拒绝（原因：T3 明确「默认视图标识不能替代 Recording Session / Video / Take 核验」）
- [x] 5.4 `[新增]` 双摄 Parent 回归：同一 Take、参考机位和计划下，第二机位的登记 Video 或 `(video_id, slot, camera_id)` 集合变化时不得复用旧 Parent（原因：Parent 来源不是单一 reference Video）

## 6. 公共 API 投影、前端归属与错误兼容

- [x] 6.1 扩展 `AnalysisApiError`（`src/services/analysisClient.ts:159`）增加结构化 `errorCode` / `errorDetails`，在 `parseErrorBody`（`:475`）内解析 `{code, message, details}`
- [x] 6.2 创建页按 `code` 分支处理 HTTP 400 与 409（兼容旧 Modular 客户端历史 400），不按状态码推断业务含义，其他 400 不得被解释为来源冲突
- [x] 6.3 来源未知的 Job 仍在公共任务管理列表可读，并可按自身 Job ID 打开合法结果与报告。素材历史、活动任务及素材入口不认领这些 Job；客户端缺少新字段时按未知处理
- [x] 6.4 前端单测：400+code 与 409+code 同分支；普通 400 落默认分支；旧任务缺字段不抛异常
- [x] 6.5 后端 Session 查询通过统一的服务端来源解析和投影筛选，前端 `libraryAdapter.ts` 使用服务端 `sourceAssetRef` 匹配 Recording/Upload 的稳定素材引用。覆盖素材卡、历史、活动任务、结果与报告入口，移除 raw-field OR 和顶层优先回退；移除 analysisClient 归一化和 dualCameraAnalysisGrouping、AnalysisTasksPage、AnalysisDetailsPage 中的原始归属兜底，按服务端引用渲染分组、标题和回跳
- [x] 6.6 为各公开路由建立显式 allowlist 投影，输出 `sourceStatus`、规范 `recordingSessionId` 和可空 `sourceAssetRef` `{kind, sourceId}`。检查创建、列表、详情、进度和报告（含嵌套/间接结果）及其他复用摘要的路由；公开 schema 和实际响应均排除内部记录、业务快照、可信位置和绝对路径
- [x] 6.7 E1 前端组件/适配器与 mock 测试，E2a 公共 HTTP 契约测试：新录制/Upload/unknown 三态、双冲突 Session 过滤、素材历史/卡片/活动任务/结果和报告与后端一致，以及 unknown 通过自身 Job ID 保持可读。验证拒绝客户端伪造和内部字段泄漏；覆盖公共引用显式为空与字段缺省，直接 Job 报告仍可读且不显示素材标题/回跳

## 7. 验收与证据（Apply 后执行）

- [x] 7.1 执行并记录 E1 源码、类型、纯函数、单元、组件、序列化、Mock 回归与 E2a 隔离 API/契约集成。E2a 用真实 FastAPI 路由（TestClient 或等价入口）、临时 SQLite 和存储根，验证创建、持久化、重读、来源核验、Legacy/Modular 复用及前端 API 请求与响应合同；组件单测归 E1。保留各层命令、用例数量和失败记录
- [x] 7.2 E2b 由 QA Agent 在隔离本地浏览器执行：真实前后端服务、临时 SQLite、临时存储根、合成视频夹具；归档请求/响应原文、数据库查询结果与浏览器证据
- [x] 7.3 负责人审阅 E2b 证据并签署结论；E3 真实录制短窗口另行申请授权，未获授权不得执行
