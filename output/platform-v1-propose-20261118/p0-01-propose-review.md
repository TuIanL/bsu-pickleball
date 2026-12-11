# P0-01 Propose 评审报告

2026-11-18 · `preserve-recording-analysis-lineage` · 提交负责人 Review

## 1. 固定 Git 基线

| 基线 | 完整标识 | 核对结果 |
| --- | --- | --- |
| Explore | `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` | 沿用 Explore 固定证据 |
| 本轮远端 `main` | `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` | GitHub 确认一致，无新增提交需要纳入影响分析 |
| 本地工作位置 | `demo/ai-race-education-coach` · `f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb` | 六份受影响主规格逐一与固定 `main` 比对一致。新文件原地落盘，保留 Coach 提交及已有未跟踪输出 |

开始时有 5 个其他在途 Change，无同名 Change。代码和主规格均以 [GitHub main 固定提交](https://github.com/TuIanL/bsu-pickleball/commit/d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08) 为依据。规格和报告仅写入本地工作区。

## 2. Explore 结论承接

承接 [Explore 完整报告](../platform-v1-explore-20261118/preserve-recording-analysis-lineage.md) 的 17 组代码证据、三条调用链和 P1–P3。方案 B 保留现有模型与字段，在已有创建和读取入口补齐服务端验证、持久化与同源候选选择。Legacy 顶层 Session 签名缺口、Modular 同哈希跨来源复用及错误版本前序均落实为规格场景和验收项。[DEC-013 方案授权](https://app.notion.com/p/41cf602574aa8196b946cc2eecb0b5db) · [DEC-012 阶段边界](https://app.notion.com/p/41bf602574aa81ccaf75e4c28b8c8ca8)

Project Architect 汇总专业审查。Backend 核对创建分派、旧自动入口和事务，Frontend 核对 Library 归属、导航和刷新，Data 核对 Track、名册和产物根。Frontend Agent 另做 QA 角色复核，核对主规格场景、任务依赖、验收矩阵及范围。QA 提出的缺会话分层验证、双摄公开任务可见性和并发前序排序均已落实。

## 3. OpenSpec 工件

| 文件 | 内容 |
| --- | --- |
| [proposal.md](../../openspec/changes/preserve-recording-analysis-lineage/proposal.md) | 用户问题、方案 B、影响、依赖及范围 |
| [design.md](../../openspec/changes/preserve-recording-analysis-lineage/design.md) | 来源契约、代码入口、兼容、存储及回滚 |
| [tasks.md](../../openspec/changes/preserve-recording-analysis-lineage/tasks.md) | T1–T7，18 个未完成任务及依赖 |
| [acceptance-matrix.md](../../openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md) | 从 Explore 追踪的 19 项验收及分级 |
| [.openspec.yaml](../../openspec/changes/preserve-recording-analysis-lineage/.openspec.yaml) | CLI 创建的 `spec-driven` Change 元数据 |

## 4. 受影响 Capability

| 既有 Capability | 增量 |
| --- | --- |
| [library-analysis-start](../../openspec/changes/preserve-recording-analysis-lineage/specs/library-analysis-start/spec.md) | 单摄创建及再次分析的来源输入 |
| [recording-analysis-bridge](../../openspec/changes/preserve-recording-analysis-lineage/specs/recording-analysis-bridge/spec.md) | 服务端核验、持久化、兼容和内部自动入口 |
| [analysis-job-orchestration](../../openspec/changes/preserve-recording-analysis-lineage/specs/analysis-job-orchestration/spec.md) | Legacy 与 Modular 的同源复用、前序及终态保留 |
| [frontend-analysis-mode-creation](../../openspec/changes/preserve-recording-analysis-lineage/specs/frontend-analysis-mode-creation/spec.md) | 专项重复提交和不确定提交后的同源历史核对 |
| [analysis-task-management](../../openspec/changes/preserve-recording-analysis-lineage/specs/analysis-task-management/spec.md) | Session 查询和工程任务卡内可达性 |
| [library-item-workspace](../../openspec/changes/preserve-recording-analysis-lineage/specs/library-item-workspace/spec.md) | 原素材任务、历史、结果和刷新恢复 |

六份增量复用既有 Capability。`analysis-artifact-lineage` 和 `recorded-task-grouping` 的现行规则用于兼容核对。

## 5. 四项核心技术边界

| 身份 | 依据与边界 |
| --- | --- |
| Source Identity | 业务来源以已验证的 Session、可空的可信 Take、必要机位及其登记关系识别。旧记录证据不足时保留原状态。 |
| Media Identity | Video ID 和内容摘要用于登记与计算输入。相同内容可属于不同录制。 |
| Analysis Identity | Job ID 标识进度和结果。Legacy 签名和 Modular 计算计划各自描述输入及运行配置。 |
| Navigation Context | `source`、`sessionId`、`return` 等字段携带用户意图与返回位置。来源真实性由服务端登记证明。 |

## 6. Legacy 与 Modular 来源语义

- **Legacy** 先归一化已核实来源，再按原计算及上下文规则签名。兼容旧签名的候选须同时证明计算与持久化来源等价。单摄显式重算创建新 Job，可证同源前序沿用摘要的 `previousJobId`，不引入 Legacy 版本序号。保留既有跨库边界，允许并发产生独立的同源 Job。
- **Modular** 保留 SourceSnapshot、plan_hash、节点 cache key 和共享机制。`ArtifactStore.submit` 在现有 SQLite 写事务内先筛同源再复用，显式前序按同源同计划的最高已保存版本选取和递增。跨 Session、跨 Take 或未知归属的候选不进入链。
- **读取** Library 列表、单项、Session 查询和工程卡采用一致的来源规则。Job 终态仍保存来源，结果与报告按原 Job ID 定位。旧字段冲突只保留诊断与直接访问。

## 7. 旧录制、Upload 和双摄兼容

已登记的 Session→Video 足以支持无 Take 的旧录制。旧 Job 接受单边 Session 或有可靠证据的 take-only 读取。未知和冲突字段保留，不批量补造。Upload 继续支持两模式和已有 Video，无须 Session 或 Take。双摄沿用联合、A/B、同步和现有任务可见性规则。

`SessionService._trigger_analysis` 在视频登记后、会话最终写盘前可使用录制服务提供的进程内事实。方案仍检查登记视频和 Take／Track 冲突，保留现有停录落盘顺序、gate 及异常恢复。

## 8. API 契约

`POST /api/analysis/jobs` 继续使用现有请求结构，接受顶层或 metadata Session，双值冲突时拒绝。Full 校验所选登记 Video，Modular 校验计划实际 `SourceSnapshot.video_id`。新的可核实录制 Job 保存两处一致的 Session、实际 Video 和可确认的 Take。无声明的普通请求沿用 Upload 行为。显式录制页面缺 Session 时阻断提交。

| 建议 HTTP | 机器码 | 条件 |
| --- | --- | --- |
| 400 | `recording_source_required` | 明确录制的请求缺少核验所需字段 |
| 404 | `recording_source_not_found` | 已声明来源的登记对象不存在 |
| 409 | `source_ownership_mismatch` | 归属冲突或候选无法唯一确认 |
| 503 | `recording_source_unavailable` | 无法查询来源登记 |

沿用 `{code,message,details}` 响应，细节只给必要字段。冲突或登记异常时不创建 Job、名册或错误版本引用。返回位置保留在界面。`GET /api/analysis/jobs?recording_session_id=` 使用公开任务的归属契约，现有 Job ID 和报告接口保留。

## 9. 分级测试矩阵

19 项 [验收矩阵](../../openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md) 全部可追踪。E1 覆盖类型、纯函数、组件和序列化。E2a 使用隔离 FastAPI、临时 SQLite 和临时存储，覆盖持久化重读、并发、错误及结果回读。E2b 在真实浏览器和前后端上从 Library 发起 Full／Modular，验证刷新、进度、结果和返回路径。第 18 项 `safeList` 独立登记。第 19 项 E3 经另行批准可用现有真实短窗口验证回溯。

Explore 的前端 53 项、后端 93 项和 3 组 API 探针为修复前基线。本轮执行提案校验，E1、E2a、E2b 及可选 E3 随实施验收。

## 10. 存储与历史风险

补齐 Take 可能将新 Legacy Job 从默认 outputs 切换到 Take 的 `analysis/<jobId>` 或既有 `_degraded`。沿用持久定位供 Worker、API 重启恢复，报告仍在 `outputs/reports/<jobId>.json`。模块 manifest 和共享结果保持现有控制面路径。旧 Video 名册及已冻快照供原 Job 读取。新任务按本次明确确认取上下文，Take 改变上下文时重新判定签名。外盘不可达走现有降级，恢复后验证原定位。

旧无来源 Job 可能进入现行 Upload 清理分支，实际影响取决于存储与引用。该风险单列，实施验收只用隔离夹具证明新录制任务清理自身产物时保留已登记原片和标定。

## 11. 回滚

按后端契约再前端投影分步交付。回滚使用基线代码和隔离结果副本，逐个验证原 Job ID 能定位 outputs、Take、降级结果、报告及模块 manifest。回滚只切换运行代码，继续保留现有字段和产物。回滚时期旧代码可能重新出现跨来源复用，记录影响并将其作为临时恢复。无需结构迁移或媒体搬运。

## 12. OpenSpec 严格校验

OpenSpec CLI `1.16.0`。执行 `openspec validate preserve-recording-analysis-lineage --strict`。结构化复核使用 `--type change --no-interactive --json`，结果 1 项通过、0 项失败、`issues: []`。`openspec status` 确认 `proposal`、`design`、`specs`、`tasks` 四项规划工件完成。静态复核确认 6 个既有 Capability、36 个增量场景，其中 18 个原场景的标题保留，并校对矩阵覆盖、任务依赖、相对链接及当期变更边界。

## 13. Notion 同步

已在总控关联的候选索引记录「Propose 进行中」，交付后将 P0-01 候选行更新为「Propose 已完成，待负责人 Review」。已回读确认该行、唯一的 P0-01 评审摘要、Change ID、仓库相对路径、规格范围、严格校验和 Review 待确认事项。页面级评审状态为「待评审」，P0-02 授权仍为 Explore。[OpenSpec 候选索引](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf)

DEC-013 回读为「已批准」。PB-027、PB-028、PB-029 回读均为「待验收」，任务属性及正文与同步前一致。未新增研发任务，仅在候选索引写入技术摘要与路径。[DEC-013](https://app.notion.com/p/41cf602574aa8196b946cc2eecb0b5db) · [PB-027](https://app.notion.com/p/41af602574aa81caa2e4f9f6ae4cf4ac) · [PB-028](https://app.notion.com/p/41af602574aa8158b605f49f98277499) · [PB-029](https://app.notion.com/p/41af602574aa81d38cccf632ee95d96e)

## 14. 负责人 Review 议题

1. 确认单摄错配使用 409，旧 Modular 400 按相同机器码兼容，以及登记暂不可用时的提示。
2. 确认缺乏旧签名等价证据、Take 关联或上下文发生变化时保守新建。旧 Job 继续按原 ID 访问。
3. [PB-029](https://app.notion.com/p/41af602574aa81d38cccf632ee95d96e) 确定 E2b 测试操作者和隔离环境。若采用可选 E3，由负责人另行授权素材与窗口。

**阶段记录**　Explore 完成。Propose 完成并提交 Review。OpenSpec strict 通过。Apply、Verify、Archive 未开始。业务代码、主规格、数据库、原始视频及模型零修改。工作区未提交，未推送，GitHub 无新建或合并 PR。P0-02 保持 Explore。
