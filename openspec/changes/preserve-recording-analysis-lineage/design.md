## Context

单摄录制的分析任务在创建路径上没有来源核验，去重路径上又不能区分候选来源。两处叠加的结果是：任务要么丢失与录制的血缘，要么被复用到一个无法证明同源的旧任务上。

本轮把 DEC-014 批准的三项口径（Q1=A / Q2=A / Q3=A）与四项技术补强（T1 Legacy 完整候选枚举、T2 Take 唯一性、T3 camera_slot 单双摄语义、T4 内部可信入口）落成可实施的技术契约。源码事实按固定 GitHub main 核查。以下本地库数字来自早期 Explore 调查，仅供估算。

基线（`d1b74f0`）：

- 单摄归属核验已存在于 `modular_v1`：`backend/app/analysis_runtime/web_sources.py:75` `verified_metadata`。Legacy 单摄缺少同等来源核验；双摄已有输入绑定核验。
- 归属冲突已经是既有 machine code：`web_sources.py` 三处抛 `AnalysisRuntimeError("source_ownership_mismatch", ...)`，但 `backend/app/api/routes_analysis.py:238` 把它映射成 HTTP 400（只有 `plan_preview_stale` 走 409）。
- 完整 metadata 参与输入签名：`backend/app/services/job_orchestration.py:489` `input_payload["metadata"] = payload.metadata.model_dump(...)`。因此「来源写进 metadata」等于「来源进入缓存身份」。
- 去重入口有两处：单摄 `backend/app/services/mock_analysis.py:332`，双摄 `backend/app/services/multiview_coordinator.py:797`，都调用 `find_by_signature`。
- `find_by_signature` 返回第一条匹配（`job_orchestration.py:729`），底层 `AnalysisControlPlane.list()` 的排序键含 `updated_at`（`backend/app/services/analysis_control_plane.py`），`updated_at` 随状态推进变化。
- `analysis_jobs` 只有两个索引：`(canonical_status, priority, queued_at, created_at)` 与 `(canonical_status, worker_heartbeat_at)`。**没有** `input_signature` 索引，候选枚举必然是 payload 全表扫描。
- `capture_takes` 有 `uq_take_source UNIQUE(source_session_type, source_session_id)`（`backend/app/models/capture_take.py:41`），本机 `backend/data/app.sqlite3` 的建表语句实测包含该约束；但 `_ensure_capture_storage_columns`（`backend/app/database.py:80`）只补列不补约束，`create_all` 也不会给已有表追加约束，所以**不能假定所有历史库都有它**。
- `capture_tracks.video_id` 可空（`backend/app/models/capture_track.py:72`）；本机实测 134 条 track 中 110 条 `video_id IS NULL`（82%），因此「video 冲突」只能由**非空** video_id 参与判定。
- 本地 `analysis_control.sqlite3` 实测 58 个 Job：15 个既无 `recording_session_id` 也无 `capture_take_id`（25.9%）；8 组签名各对应 2 个 Job，其中存在「同 Session 同 Take、一个 canceled 一个 succeeded」的真实配对。这直接证明「多个同源候选」不是假设。

## Goals / Non-Goals

**Goals**

1. 单摄 Full 与 Modular 创建路径共用一套可核实的来源归属核验，错误码口径统一。
2. 任务复用收敛为「计算签名等价 **且** 来源等价」；来源不可证的旧候选一律不复用。
3. Take 解析可区分零个、唯一、多个与查询失败四态，四态各有确定对外语义。
4. 内部自动分析在「最终 Session 尚未落盘」时仍能取得可信来源，且该信任不可由 HTTP 伪造。
5. 单摄 `camera_slot` 可省略的既有行为不变；双摄绑定契约不变。
6. 保留 Legacy 签名算法、Modular `plan_hash` 算法和节点缓存键。规范化 metadata 可能改变新 Legacy 签名值，历史签名原样保留；无 DDL、无回填、可回滚。

**Non-Goals**

- 不做历史 Job 的来源回填或重写；不改写旧 payload。
- 不引入新表、新列、新索引，不合并 SQLite，不迁移文件。
- 不重写 `analysis_signature` 的构成；不引入模糊签名匹配来提高复用率。
- 不改双摄 Parent/child 可见性、机位角色、同步锚点与融合逻辑。
- 不实现预录双摄导入、媒体中心、评分、PDF、云边通信。
- 不执行 E1/E2a/E2b/E3。

## Decisions

### D-01 内部 Job 记录与来源快照

main 的 `JobStore._model()` 把 `payload_json` 校验为 `AnalysisJobSummary`，save、claim、状态变更和 `_persist_payload` 会重新序列化，未声明字段可能丢失（`job_orchestration.py:537-572,671-788`）。`routes_analysis.py` 还直接使用 Summary 生成响应。采用一个独立于公共 DTO 的内部 `AnalysisJobRecord`，保持现有公共业务字段在 JSON 中的键名和位置，额外声明两个可空的内部字段：

- `recordingSourceSnapshot`：业务来源快照，区别于 Modular Planner 的计算输入 `SourceSnapshot`。字段为 `kind`（recording/upload）、`sessionType`、`sessionId`、`videoId`（Registry ID）、`captureTakeId`、`cameraSlot`（规范机位）、`viewBindings`（双摄完整三元组）、`provenance`、`declaredBy`、`fingerprint`。`unknown` 是读取解析结果；新录制必须核实。显式 Upload 的 provenance 为 none，未登记 CLI 输入可无 videoId，按 D-03 独立提交。
- `trustedArtifactLocation`：由 StorageService 生成的内部定位记录，结构和边界见 D-11。

**创建与读写**：Legacy 单摄、双摄 Parent 及其已有 Child 创建路径、Modular service 和可信停录调用先用 D-03～D-07 核验来源，再由服务端构造内部记录。内部字段与其所绑定的任务数据在首次发布/排队前一起写入同一 `analysis_jobs.payload_json`。JobStore 的 get/list/create/update/save、`_model`、`_persist_payload`、claim、retry、进度及终态更新统一使用内部模型和持久化序列化器。按 Job ID 在事务内合并状态补丁并保留两项不可变字段，旧调用方的局部更新和外部 DTO 均无权清空或覆盖；Worker 从同一内部记录读取，禁止经过公共 Summary 再保存。`mock_analysis.py` 的缓存、兼容 JSON 镜像、恢复装载和局部更新同样走内部序列化器，或者只提交状态补丁；旧镜像不能覆盖控制面已有的内部字段。内部字段缺失的旧记录读为 null，再走 D-03/D-11，读取不回填。损坏的可选字段拒绝用于认领或定位，保持 Job ID 可读，并记录诊断。

**导出边界**：公共 Summary 不继承内部记录。服务端显式列出公开字段生成响应并通过 Summary 校验，统一用于创建、列表、进度/详情、取消/重试、报告/结果中的任务投影和模块恢复响应（D-12）。快照、可信位置、绝对路径及内部审计字段从公开响应排除。HTTP 请求没有可授予信任的字段，包括在自由 metadata 内嵌的快照、位置或 sourceStatus。

**签名**：两个内部字段均不参与计算签名。Legacy 保留原字段和值参与签名的规则，规范化后 metadata 的值可能变动。旧签名不回算、不改写；Modular 计算身份见 D-08。

### D-02 候选完整枚举与稳定排序（T1）

**问题**：`find_by_signature` 返回首条，且首条顺序随 `updated_at` 漂移。

**决定**：

1. 新增只读方法 `find_all_by_signature(input_signature, config_signature) -> list[AnalysisJobRecord]`，一次 `list()` 扫描收集**全部**签名匹配的 Job，**不按状态过滤**。
2. 调用方（`mock_analysis.py` / `multiview_coordinator.py`）改为：
   枚举 → 逐个判定来源等价 → 在等价集合中排除不可复用状态，再按不可变字段选一条 → 无合格候选则新建。
3. 以 UTC 创建时刻降序、再按 Job ID 字符序降序（`createdAt DESC, id DESC`）选择同一候选集合中的第一条。三种可复用状态无优先级。无法解析的历史创建时刻排在有效时刻之后，同样按 ID 决胜。禁止使用 `updated_at`。
4. `find_by_signature` 保留既有对外语义（仅按签名与状态匹配、返回首条），但**不再作为复用判定入口**。只按签名的兼容入口不改变其既有调用语义；新复用路径使用上述排序；复用与否必须由来源等价筛选决定，因此 `find_by_signature` 的返回值 MUST NOT 被直接拿去复用。

**为什么状态不参与来源判断**：来源是否可证，只取决于候选持久化的来源事实，与它成功、失败、取消还是运行中无关。若先用状态筛掉 `failed`/`canceled` 再判断来源，就会出现「因状态看不到候选」而误判为「无任何候选」的偏差。因此顺序必须是：**先按来源判定资格，再按状态判定可复用**。

**可复用状态集合**：沿用既有 `{queued, running, succeeded}`。`interrupted`、`failed`、`canceled` 保持不可复用（本机 58 个 Job 中 8 个 `interrupted`、15 个 `canceled`，沿用既有语义，不扩大）。

**查询成本与上界**：`analysis_jobs` 无签名索引，枚举成本为 O(N) payload 反序列化，与既有 `find_by_signature` 同阶（它本身也是全表 `list()`）。本机 N=58，量级无风险。**不新增索引**（属 DDL，超出本 change 范围）；若未来 N 进入 10^4 量级，另立 change 增加索引，届时语义不变。

**不做的事**：不做模糊签名匹配，不做「元数据相似」推断，不为提高复用率放宽任何来源条件。旧候选签名无法逐字等价 → 不复用（Q2）。

### D-03 来源身份等价、规范机位与历史声明（Q2）

解析器供新请求、历史候选及公共归属共用。新请求解析全部受支持的来源入口：顶层、metadata、Modular 计划实际 Video 和权威 `source_binding`。同一属性的重复声明必须一致。服务端核验 Session、Take、Video、Track 和双摄绑定（D-04～D-07）。新请求的失败按 D-05 返回；历史候选不可证明时为 unknown，不阻止合法新请求独立建 Job。

历史记录优先读取合法内部快照。没有快照时归并顶层及 metadata 声明，逐项检查冲突，并用既有登记或冻结的双视角绑定重新核验。任何冲突、证据缺失或登记不可访问均判 unknown；两处均无录制声明也不能据此认定普通 Upload。仅明确标为普通上传、并有独立可信登记证明 Job 绑定该上传 Video 的历史记录才可确认 Upload。整个读取过程不回填。

**先核验再规范化**：

1. 核验完成后确定 `sessionType`、`sessionId`、Registry `videoId`、`captureTakeId`。明确无 Take 记 null。双摄使用原有完整 `(videoId, slot, cameraId)` 集合，三元组按字段字典序排序。
2. 单摄用同一登记关系为对应 Video 唯一确定规范 slot。显式 slot 与登记冲突即拒绝。缺省能唯一证明时内部可记该 slot；无唯一证据则记 null，禁止用默认显示机位补齐。明确但未能核实的 slot 不得作为身份依据。相同且已核实的 Session/Video/Take 双方均无 slot 时可按 null 比较；一侧无法证明而另一侧有已核实 slot 时不等价。
3. 规范身份元组固定为 `(kind, sessionType, sessionId, videoId, captureTakeId, cameraSlot, viewBindings)`，其中双摄 Parent 的单机位字段不充当独立身份，参考视角继续依照计算合同。fingerprint 由固定元组的紧凑 UTF-8 JSON（null 显式、无 ASCII 转义、数组按上文排序）求 SHA-256。审计字段、路径和时间不入键。读取时对已持久化规范元组校验摘要完整性，再统一核验/规范化后比较实际身份。旧记录用当前经核验的规范元组生成临时摘要，原始 slot 缺省或原始摘要不得否定已证明的等价。
4. `source_identity_equivalent()` 只比较受信任的规范身份。录制双方可分别是 verified_internal 与 verified_declared；`declaredBy` 不比较。Upload 双方均须已确认无录制来源，且同一非空 Registry Video ID。相同字节、SHA 或计划哈希不产生媒体别名。既有 CLI 裸输入和无法唯一定位 Video 的合法提交可独立建 Job，不参加 Job 复用、版本前序或素材归属。unknown 永不等价。

同源比较为只读。已核验请求遇到旧候选身份或计算签名不能证明（Q2 情形 A）可独立新建；新请求本身缺失、不存在、归属冲突、登记不可访问（情形 B）必须按 400/404/409/503 拒绝。

### D-04 Take 唯一性四态（T2）

**问题**：`get_capture_take_by_source` 返回 `.first()`，无法区分零个、唯一、多个、异常。

**决定**：新增只读解析 `resolve_recording_take(db, session_type, session_id) -> TakeResolution`，结果为四态之一：

| 状态 | 判据 | 处置 |
|---|---|---|
| `none` | 查询成功且命中 0 条 | 允许 `session-only`（前提：Session 与 Video 已核实） |
| `unique` | 查询成功且命中恰 1 条 | 进入 Session/Video/Track 一致性核对 |
| `ambiguous` | 查询成功且命中 > 1 条 | **409 来源不唯一**，不自动选择 |
| `unavailable` | 查询抛错、连接失败、超时、存储不可访问 | **503**，可重试 |

**显式 Take ID 边界**：请求若提供 `capture_take_id`，先按 ID 查询该 Take。ID 不存在 → 404 `recording_source_not_found`；存在但归属 Session/Video/slot 不符 → 409 `source_ownership_mismatch`；查询异常 → 503 `recording_source_unavailable`。显式 ID 不得因 Session 下查询为零而降级为 `session-only`。只有请求没有显式 Take ID，且按 Session 查询成功返回 `none` 时，才允许 `session-only`。

**实现约束**：

1. 不得用 `.first()` 代替计数。用 `query(...).limit(2).all()` 一类有界读取：`len == 0` → `none`，`len == 1` → `unique`，`len == 2`（截断即足以判定）→ `ambiguous`。避免 `count(*)` 与无界读取。
2. 不依赖数据库唯一约束做判断。约束在当前 schema 存在（见 Context），但历史库可能缺失；约束是冗余保险，不是判定依据。
3. 异常必须显式捕获并转为 `unavailable`，**不得**让异常冒泡成 500，也不得吞掉后当作 `none`。禁止 `except Exception: pass`。
4. 只有 `none` 才允许 `session-only`；`ambiguous` 与 `unavailable` 一律不得降级。

**Track 与 Video 一致性**（不新增表/列）：

- 期望映射复用既有只读适配：`SyncAnchorAssetService._registered_inputs(take)`（`backend/app/services/sync_anchor_service.py:126`）从 `recording_session.json` 的 `registered_video_ids` 与 `camera_slots` 读出 `slot → video_id → camera_id`。
- 冲突判定：请求声明了 `cameraSlot` 且该 slot 的登记 video 与请求 `videoId` 不等 → 409。
- `capture_tracks.video_id` 为空表示「该轨未登记视频」，**不构成冲突**（本机 82% 的 track 即如此）；只有非空且与请求 video 不等才判冲突。
- 同一 Take 下同一 slot 出现多条非空且互不相同的 `video_id` → 409（来源不唯一）。

**不改结构**：不新增唯一索引、不改表、不做数据清理。`uq_take_source` 缺失的历史库按 `ambiguous` 逻辑处理即可，无需修复。

### D-05 错误码矩阵与 409 迁移（Q1）

**决定**：来源错误对外统一 `{code, message, details}`（沿用 `routes_analysis.py:238` 的既有信封与 `redact_public_strings` 脱敏）：

| 情况 | HTTP | code |
|---|---:|---|
| 请求声明了录制来源但缺少可解析的 Session/Video（例如只给 `capture_take_id`，既无 `recording_session_id` 也无法从 Take 推出所属会话与视频） | 400 | `recording_source_required` |
| 声明的 Session / Video / Take 在登记中不存在 | 404 | `recording_source_not_found` |
| 来源归属冲突（Session↔Video↔Take↔slot 任一不一致，或多候选 Take） | 409 | `source_ownership_mismatch` |
| 来源登记暂不可访问（DB 异常、超时、存储离线） | 503 | `recording_source_unavailable` |

**请求声明冲突**：`AnalysisJobCreate` 顶层 `recording_session_id` / `camera_slot` / `videoId` 与 `metadata` 内对应来源声明先统一解析。两处均有同一概念且值冲突 → 409 `source_ownership_mismatch`，不得挑选其中一处。只在一处声明时，按该入口的契约归一化后仍须服务端核验；两处都未声明录制来源时才走 Upload。

**Modular 错误顺序**：submit 在 `planner.plan()` 或预览哈希比较前统一检查顶层、metadata 和 `source_binding.take_id` 的重复声明。先拒绝互相矛盾的声明（409），再按 D-04 定位任一入口明确给出的 Take（缺失 404、查询异常 503）。随后沿用 Planner 的权威同步 revision、指纹、三元组及预览哈希校验完成绑定和计算计划；有效 Take 的已有同步准备/过期错误沿用各自契约。普通单摄无绑定时同样经过显式 Take 检查与登记验证。这样现有 `take_context` 内部缺失 Take 转为 `source_binding_invalid` 的 400 不会先于已批准的 404/503 对外契约。

**HTTP 映射**：路由必须显式映射 `recording_source_required → 400`、`recording_source_not_found → 404`、`source_ownership_mismatch → 409`、`recording_source_unavailable → 503`，以及既有 `plan_preview_stale → 409`。来源查询中的已知数据库/存储异常须在来源服务转换为 `recording_source_unavailable`，不得落入通用 500 或默认 400；其他错误保留各自既有映射。

**兼容**：

- 旧 Modular 客户端读到 400 的历史行为继续可解析：前端**必须**按 `code` 判定，`status` 只作为展示信息。
- 新后端**只发 409**，不为兼容继续发 400。兼容责任在前端解析层，不在后端双发。
- `details` 必须脱敏（复用 `redact_public_strings`），不得回显绝对路径或 `session_dir`。

**对外文案**：`message` 面向用户，说明「该分析请求与录制来源不一致，请从录制页重新发起」一类可行动信息；不含内部 ID 堆栈。

### D-06 camera_slot 单摄/双摄语义（T3）

**实测事实**：

- `AnalysisUploadMetadata.camera_slot: Literal["cam_1","cam_2"] | None = None`（`backend/app/schemas/analysis.py:174`）—— **可省略，无默认值**。
- `AnalysisJobCreate.camera_slot` 同样可空（`schemas/analysis.py:268`）；`AnalysisJobSummary.cameraSlot` 也可空（`:366`）。
- `cam_1` / `cam_2` 在系统里有三种身份：`CaptureTrackSlot` 枚举（`models/capture_track.py:20`）、双摄 view id（`MultiViewViewPayload.viewId`、`JointViewInput.camera_slot`）、`SourceJobRef.cameraSlot`。**都不是**物理摄像机身份。
- 物理身份另有字段：`CaptureTrack.camera_id`、`CameraSlotConfig.camera_id`、请求侧 `cameraId`。
- 单摄轨道由 `CaptureTrackSpec(slot="cam_1", ...)` 硬编码创建（`backend/app/camera/session_service.py:297`、`:905`）—— 单摄的 `cam_1` 是**轨道创建产物**，不能反证摄像机身份。
- 既有绑定校验已经存在：`multiview_coordinator.py:101-108` 校验标定场景的 `camera_id`/`video_id`/图像尺寸与请求一致；`web_sources.py:92-104` 校验登记 slot 对应的 video 与请求 video 一致。

**决定**：

1. **单摄**：`camera_slot` 保持可选。省略时不写请求/兼容默认值，内部规范 slot 仅允许由唯一登记得出（D-03），也不因此拒绝请求；来源核验只依赖 Session + Video（+ 可核实 Take）。默认视图标识 `cam_1` 不参与来源判定。
2. **单摄显式传入合法 slot**：允许；若该 slot 在 Take 登记中指向的 video 与请求 video 不一致 → 409。
3. **单摄传入非法值**：由既有 `Literal` 校验返回 422，不新增错误码。
4. **双摄**：创建核验完全沿用既有绑定契约（scene 标定 provenance、`referenceViewId` 必须在 views 内、`validate_binding` 的 `(video_id, slot, camera_id)` 三元组集合相等）。双摄 Parent 的来源快照必须记录该次核验的完整三元组集合；来源等价比较时集合必须完全相等。任何一路 Video、slot 或 camera_id 变化都不得只凭参考机位与 `plan_hash` 复用旧 Parent。本 change 不重写绑定契约。
5. **共享约束**：`camera_slot` 永远不是来源身份。任何实现都不得用「slot 匹配」单独证明来源；必须至少同时满足 Session 与 Video。

6. **仅带 slot 的请求**：`camera_slot` 单独出现不构成来源申报，按无来源（Upload）处理；该 slot MUST NOT 写入来源快照，也 MUST NOT 因此返回 400。

**Modular 调用边界（W1）**：无 `source_binding` 的单摄保留 `verified_metadata()` 直接用 `_registered_inputs()` 核对登记，后者可返回单路。D-04 为它补充 Take 四态与显式错误语义。带权威同步绑定的双摄经 `validate_binding()` 进入 `take_context()`，该函数要求双路 provenance；保留既有同步 revision、指纹及三元组合同。内部停录入口走 D-07，不从 HTTP 或绑定缺省获取信任。源码见 `web_sources.py:20-32,59-110`、`sync_anchor_service.py:126-164`。

### D-07 内部自动分析可信入口（T4）

**问题**：`stop_session` 在 `_trigger_analysis` 之后才更新 `SESSIONS[]` 并 `_persist`（`session_service.py:459` 与随后的 `session = session.model_copy(...)`）。触发时刻：

- 内存 `SESSIONS[session_id]` 仍是 `status="recording"`、`video_id=None`；
- 磁盘 Session JSON 还是旧快照。

任何「重新读 Session 再核验」的实现都会在此刻失败。

**决定**：引入进程内可信来源上下文，由 `stop_session` 构造并直接传入创建入口：

```text
@dataclass(frozen=True)
class TrustedRecordingSource:
    session_id: str
    video_id: str
    capture_take_id: str | None
    camera_slot: Literal["cam_1", "cam_2"] | None
    issued_by: Literal["session_stop"]
```

**约束（逐条对应 DEC-014）**：

1. **仅由录制停止服务构造**：唯一构造点是 `SessionService.stop_session` 内部的私有方法；不在其它模块提供构造入口。
2. **与本次正在停止的 Session 绑定**：`session_id` 取自 `stop_session` 的入参对象，不取自请求、不取自 metadata。
3. **使用本次成功登记的 Video**：`video_id` 是 `video_service.register_recording(...)` 的返回值；登记失败则该分支不进入（既有 `if session.auto_analyze_after_stop and video_id` 门控不变）。
4. **冲突核验**：进入创建前仍执行 D-04 的 Take 四态核验，但 **Track/Video 比对以 `TrustedRecordingSource.video_id` 为事实源**，MUST NOT 读取尚未写盘的 `recording_session.json`。原因：`_registered_inputs` 依赖该文件（见 D-04），此刻仍是旧快照，会把本次刚登记的视频判成缺失，导致合法内部来源被 409 拒掉。仅当快照中已包含该 video 时才用 `_registered_inputs` 做交叉核对；确属冲突则**不创建**，只记内部日志，不影响停录结果。
5. **与普通请求同一归一化路径**：可信上下文只替代「来源如何获得」，之后走与 HTTP 路径相同的 `recordingSourceSnapshot` 归一化与候选复用流程。
6. **不进公开 Schema**：`TrustedRecordingSource` 不作为 `AnalysisJobCreate` 字段存在；创建入口以 **keyword-only 参数**接收（`create_analysis_job(payload, *, trusted_source=None, db=None)`），HTTP 路由永不传该参数。
7. **不可由外部伪造**：不接受 `metadata.trusted`、URL 参数、header、`session_dir` 之类任何外部信号；`declaredBy` 只能由代码路径决定。
8. **失败不破坏停录**：`_trigger_analysis` 既有 `try/except` 保留；异常只记日志，`job_id` 保持 `None`，随后照旧构造 completed 会话、写 `auto_analysis_job_id=None`、`_persist`、`write_capture_metadata`。
9. **补齐来源字段**：`_trigger_analysis` 组装的 metadata 增加 `recording_session_id=session.session_id`（与既有 `capture_take_id`、`session_dir` 并列）。这一步的目的是让自动任务**有可核验的来源**（血缘与来源判定），MUST NOT 被解读为「提升复用率」：metadata 中的 `fileName`、`matchTitle`、`session_dir` 仍与 Web 请求不同，且整份 metadata 参与签名，因此两者签名通常仍不相等。压缩这些差异**不在**本 change 范围内。

**顺序不变**：停 FFmpeg → 登记视频 → `auto_analyze_after_stop and video_id` 门控 → `rally_context_enabled` 门控 → 触发创建 → 构造 completed 会话 → `SESSIONS[]` 与 `_persist` → `write_capture_metadata`。

### D-08 事务、并发与版本

- **事务边界**：来源核验是纯读；不写业务表。创建 Job 的写入点保持既有位置（`_JOB_STORE.create_job` / `ArtifactStore.submit`），不新增跨库事务。Modular service 向 ArtifactStore 传已核验的内部记录；ArtifactStore 在现有控制面事务中解码候选为内部记录，用同一序列化器写 Job、计划及引用。返回选中的内部记录/ID，再由 HTTP 边界投影。不得在 SQLite 写锁内另起连接写控制面；外部登记只读，无法复核的旧候选跳过。
- **并发**：`recordingSourceSnapshot` 在创建时一次写入且此后不变，不做条件更新，因此不引入新竞态。控制面既有 `BEGIN IMMEDIATE` + `insert_if_missing` 语义不变。
- **Modular Job 复用**：`ArtifactStore.submit()` 在既有事务内枚举同 `plan_hash` 候选。普通提交仅可复用来源身份等价且状态为 `queued`、`running` 或 `succeeded` 的候选；先筛来源，再筛状态。不得因 `verified_metadata()` 已核验本次请求就跳过候选来源核验。
- **Modular 版本关联**：`requestNewVersion=True` 跳过 Job 复用，但设置 `previousJobId` 前仍必须筛选来源等价候选；按不可变时间与 Job ID 稳定选择同源前序任务。不存在同源签名/计划前序时省略 `previousJobId`、从版本 1 开始。Legacy 主规格已有新版本关系场景，但当前单摄 `mock_analysis.py:325-359` 只跳过去重。实施时从 D-02 的同输入/配置签名、同源且可复用状态集合按同一排序取前序，始终新建并设置版本号与前序。同源合格前序缺失时从版本 1 开始。Modular 前序维持当前可引用所有状态的语义，普通提交仍限定三种可复用状态。Upload 的两种选择均需要同一非空 Registry Video ID。
- **双摄 Parent 来源身份**：双摄快照记录既有 `validate_binding` 核验过的完整三元组集合；第二路登记 Video 或任何绑定成员变化时，Parent 不得复用。
- **plan_hash / 节点缓存**：`modular_v1` 的 `plan_hash` 算法、ArtifactStore 节点发布记录和既有缓存键完全不变。`recordingSourceSnapshot`、Session/Take 身份不得加入 `plan_hash` 或计算缓存键；只有现有缓存合同判定实际输入等价时才可共享计算产物。共享计算结果不合并 Job 身份或来源血缘。
- **Status quo**：`is_runnable` 的判定、`claim_next` 的选择、worker 心跳与租约全部不改。

### D-09 存储根与历史产物

- 保留 StorageService 的既有受控根和兼容历史读取路径。新 Job 的读写先经 D-11 判断，已登记卷不可用时不得进入旧本地降级分支。
- 不调用任何会 `mkdir` 的解析函数来做只读核验；来源核验只读 `recording_session.json` / `registered_video_ids` / `capture_takes` / `capture_tracks`。
- 外接盘离线时：Take 解析返回 `unavailable`（503），**不**退化为本地路径、不写新目录。
- 历史产物根与 Job 历史按原 Job ID 可达，不做搬移。

### D-10 分级验收与 E2b 执行安排（Q3）

- E1 为源码、类型、纯函数、序列化、单元、组件及 Mock 回归。
- E2a 为隔离 API/契约集成，使用 FastAPI/TestClient 或等价真实 API 入口、临时 SQLite 和临时存储根。覆盖创建、持久化/重读、来源验证、两引擎复用/版本和前端实际 API 请求/响应映射。组件 Mock 单独属于 E1。

`E2b` 为**未来 Apply 之后的必验项**，本轮 Propose 不执行。正式口径：

| 项 | 要求 |
|---|---|
| 执行者 | QA Agent |
| 环境 | 隔离本地浏览器（真实前后端服务，不是 mock） |
| 数据库 | 临时 SQLite（临时路径，非 `backend/data/app.sqlite3`） |
| 存储根 | 临时存储根（非外接盘、非 `data/outputs`） |
| 素材 | 合成视频夹具（非原始比赛视频） |
| 禁止 | 不访问生产库、不修改原始视频、不使用真实生产摄像机 |
| 证据 | 请求/响应原文、数据库查询结果、浏览器操作截图或录屏，可复核 |
| 审阅 | 负责人审阅证据后才可标 E2b 通过 |

`E3` 真实录制短窗口仍需负责人单独授权，不在 Apply 自动放行范围。

### D-11 可信产物位置与历史兼容

`trustedArtifactLocation` 采用受控 `storageId` 与根内 `relativeKey`，附 Job ID、核验的 Session/Take/Video 或绑定集合身份摘要。来源服务提供已验证关系，StorageService 从服务端登记的 Take 位置、Session 位置（含内部停录服务掌握的服务器位置）或为该 Job 配置的受控输出根计算定位，始终由 StorageService 验证根和相对键。Modular 复用既有 ArtifactStore 目录/manifest 逻辑位置，Job 定位只负责 Job 级产物，不能覆盖节点 manifest 的存储 ID、发布或缓存规则。

**重启后的根解析**：Legacy 的 storageId 是带类型的稳定引用。Take 根指向已验证 Take ID 及其现有持久化存储字段，Session 根指向 Session 类型和 ID 的服务端登记记录，配置根以 StorageService 配置中的稳定根槽位解析。停录触发前已有创建 Session 时持久化的存储位置（session_service.py:177–196），即使最终 Video 关联尚未写出，也可用 D-07 核验的本次 Video 及该稳定存储登记建立绑定。Worker 只用该持久化位置核对根，来源绑定用 Job 内部可信记录，保持先触发后落盘的顺序。位置登记确实不能核验时报告暂不可用。保留完整定位证据的服务器写入发生在 Job 排队前；会话后续落盘顺序沿用 D-07。

记录冻结根槽位、服务器登记位置的规范摘要及外接根的预期卷标识。外接标识来自服务端读取的持久卷 UUID 或已配置且可验证的挂载源标识；不能用目录存在、卷显示名或只在当前启动有效的设备号代替。重启时从同一个 Take/Session 登记或配置槽位重建根，核对持久化摘要，并向 OS 查询真实挂载和卷标识。在执行 mkdir 或打开文件前确认挂载及容器路径；空挂载目录、替换卷、找不到原映射或无法证明匹配均是 location_unavailable，不重新分配根。无持久卷证据的历史位置按下文受控兼容处理，不为旧挂载补造事实。Modular 共享节点继续用 ArtifactStore 自己的注册表；独立 Job 级配置根可沿用其校验模式。

第一次写入 Job payload 时冻结所选位置，包含 pending 产物也能确定的稳定 Job 相对键，在 Worker 可见前持久化。状态更新保留此键。Worker 重启通过 JobStore 读回内部记录，按 Job ID 和来源绑定校验，再解析受控 storageId 与相对键。已写入的归属和已发布产物定位不因登记表补配、卷变更而悄悄换根；不一致时返回不可用。读操作不创建目录。Legacy dispatcher 的 `analysis_executor_dispatch.py:151–158` 目前直接用 `metadata.session_dir` 注册根，必须切换为内部记录解析。所有新 Job 的执行/写入、报告/结果、素材导出及运行轨迹读取统一经过此解析器，先于旧注册、本地 fallback 和 mkdir。解析必须限制在服务端配置/登记根以内，拒绝绝对键、父目录穿越、符号链接逃逸及未知根。HTTP 的 session_dir 不用于打开、派生、写入或回退，也不会被复制成定位记录；其作为兼容签名输入仍按原算法处理。

| 状态 | 规则 |
|---|---|
| 未配置 | 创建时按已核验 Take → 已核验 Session（含 session-only）→ StorageService 为该 Job 指定的受控任务位置，只有前一层确定未配置才查下一层。全部缺失返回 location_unavailable。 |
| 已配置且可访问 | 校验归属、根和键，冻结本次选择，读写使用同一位置。 |
| 已配置但卷离线/不可读 | location_unavailable，保持原逻辑位置；不得使用较低优先级或本地 degraded 根代替（现有 `resolve_capture_job_root` 有本地分支，新记录必须在进入前拦截）。 |
| 位置无效、不可信、登记不可验证 | 停止定位并报告不可用，禁止回退。来源登记暂不可用仍按 D-05 处理；来源未知与产物离线是不同状态。 |

历史记录缺少新字段时，通过其既有 ArtifactRef/manifest、已登记的 Job/Take/Session 位置或原 Job ID 的受控输出目录查找已发布产物。仅在可独立证明登记归属并符合受控根时兼容旧位置；仅有旧 metadata 路径不足以取得信任。已发布的历史 degraded 产物可按原标记读取，不能冒充原外接卷产物。保留既有公共逻辑引用和受权限控制的读入口，HTTP 不返回内部路径、根 ID 与内部定位结构。

**回滚**：旧版本可以读取原业务字段和既有历史 ArtifactRef。旧 JobStore 写回可能丢弃新字段，故回滚前停新提交并排空/暂停依赖新记录的 Worker，阻止所有旧写入进程接触含新字段的记录，包括旧 API 的取消、重试、重存和后台维护。发布切换前确认新版写入口保留字段，或把这些记录隔离为只读并保留新读取兼容层。仅依赖新定位的 Job 由兼容读取层访问，不能承诺原二进制能读该字段。回滚演练检查已发布历史产物、逻辑引用与权限继续可用。

### D-12 公共来源投影与统一素材归属

使用 D-03 同一服务端解析，向公共 `AnalysisJobSummary` 投影 `sourceStatus`、兼容 `recordingSessionId`、核验后允许公开的 Video/Take/slot 信息，以及可空 `sourceAssetRef = {kind, sourceId}`。服务端生成 sourceAssetRef 前须确认同一当前资产的完整关系，含双摄 Parent 全绑定，使用现有 Library ref：recording/sync_recording 为规范 Session ID，upload 为 Registry Video ID。类型和值均须匹配。客户端只比对该引用，不复刻凭证检查。单路子任务的归属和可见性沿用既有 Parent/Child 合同。

| 来源 | 状态与准入 |
|---|---|
| 合法内部录制快照，或完整一致且重核验的历史录制声明 | verified_recording，可安全提供录制标识。只在当前资产关系经核验且可读时发出素材引用。 |
| 已确认普通 Upload | upload，录制标识为空。仅登记 Video ID 可用并匹配时发出上传素材引用。 |
| 历史冲突、缺失、无法证明或重核验暂不可用 | unknown，录制标识和素材引用为空；不猜测 Upload，仍可按 Job ID 使用原授权访问详情和自身结果/报告。 |

`GET /api/analysis/jobs?recording_session_id=...` 只返回受现有授权约束、sourceStatus 为 verified_recording 且已确认录制引用匹配该 Session 的任务；同 ID 有录制类型歧义时不认领。Library 录制卡、上传卡、历史、活动任务及素材结果/报告入口使用同一引用。缺失新字段的旧响应按 unknown 兼容，仍能走一般任务页。素材选中 Job 必须有同一引用并符合现有可见性/可用性检查，不能把 unknown 伪装成素材结果。禁止使用原始顶层/metadata 的 OR、优先级兜底或视频路径猜测。素材归属结果不作为批量删除或清理的输入；既有录制批量清理有独立的服务端准入合同，本轮不改变其授权或候选集合。

实施检查点还包括 `analysisClient.ts` 的旧摘要归一化、`dualCameraAnalysisGrouping.ts` 的录制/上传分组、`AnalysisTasksPage.tsx` 的卡片与回跳，以及 `AnalysisDetailsPage.tsx` 的报告标题/素材链接。明确为空的来源投影不可被旧字段覆盖。没有归属时，直接读取的报告保留自身标题和原授权，不显示虚假的素材标题或回跳。

D-01 的允许字段投影覆盖 `routes_analysis.py` 创建、列表、进度/详情、取消、结果回退和报告，及 `routes_analysis_modules.py:104-111` 的 resume 和其他嵌套/复用任务摘要出口。覆盖响应模型和实际 JSON 旁路。自由 metadata、日志或递归结果不得旁路携带快照、来源审计、内部定位和本机绝对路径。

## Risks / Trade-offs

| 风险 | 影响 | 缓解 |
|---|---|---|
| 来源判定过严导致复用率下降，重复计算增多 | 算力与等待时间上升（单摄 CPU 推理慢） | 这是 Q2 的**有意选择**：宁可多建，也不复用不可证任务。补齐来源字段只改善可追溯性；metadata 中其他签名字段仍可能让同源请求产生不同签名，本 change 不承诺提升复用率 |
| `recordingSourceSnapshot` 不进签名 → 同签名异来源共存 | 状态集合内出现多条等价候选 | D-02 的稳定排序 + D-03 规范身份比较把选择变成确定函数 |
| 全文枚举为 O(N) payload 扫描 | N 大时创建变慢 | 与既有 `find_by_signature` 同阶，本机 N=58；不新增索引（DDL 超范围），留作后续独立 change |
| 历史库缺 `uq_take_source` | 可能出现同源多 Take | D-04 四态显式判定，`ambiguous` → 409，不依赖约束 |
| 单摄 Take 无法进入 `take_context`（要求 2 路 provenance） | 误接会导致 `authoritative_sync_required` | D-06 保留单摄登记校验并补齐四态；以测试固定 |
| 409 化改变既有客户端行为 | 旧客户端可能把 409 当未知错误 | 前端按 `code` 判定；`analysisClient` 增加结构化 code（`src/services/analysisClient.ts:159`、`:475`） |
| 内部可信上下文被误用为「绕过校验后门」 | 信任边界失守 | 构造点唯一、keyword-only 参数、不进 schema、不可由 metadata 伪造（D-07 第 1/6/7 条） |

## Migration Plan

1. **无迁移**。不新增表/列/索引，不改 SQLite schema，不移动文件。
2. 部署顺序建议（Apply 阶段）：先上后端（来源核验 + 409 + 快照写入），再上前端（code 解析）。后端先行时旧前端会把 409 显示为通用错误，但不会误判成功 —— 这是可接受的降级。
3. 回滚：按 D-11 保护依赖新字段的 Job，兼容读取原公共业务字段和既有历史产物。
4. 历史 Job：不改写、不回填、不删除。来源快照或 provenance 缺失等价于 `unknown`，不得等同于显式 Upload 的 `none`；一致且可重新核验的旧声明可临时参与来源筛选，不可证明的仍不可复用。

## Open Questions

- 无阻塞性未决项。以下为实现期需在 apply 时以测试固定的细节，不影响本轮 Propose 收口：
  - 来源核验服务的具体模块落点与函数命名（建议 `backend/app/services/recording_source_service.py`）。
  - 前端 `sourceStatus` 的 UI 文案与无障碍标签；API enum 值已固定，展示文案不改变三态语义。
