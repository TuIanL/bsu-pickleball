# P0-01 Propose Finalization 报告

Change：`preserve-recording-analysis-lineage`
日期：2026-11-21
依据：DEC-013（方案 B，仅授权 Propose）、DEC-014（Q1=A / Q2=A / Q3=A）
状态：**Propose 已完成，strict 通过，待负责人最终 Review；Apply 未授权。**

---

## 0. 必须先看的一件事：Propose 初稿在本工作区不存在

本轮任务的前提是「Propose 初稿已经形成，禁止新建重复 Change，继续修改既有工件」。实际检查结果与该前提不符，必须先说明，否则后文所有「修订」都是错的表述。

工作区 `openspec/changes/preserve-recording-analysis-lineage/` 在动手前只有一个文件：

```
openspec/changes/preserve-recording-analysis-lineage/specs/.DS_Store
```

即：目录存在、`specs/` 子目录存在、**proposal.md / design.md / tasks.md / acceptance-matrix.md / .openspec.yaml / 六份 spec delta 全部缺失**。同时 `output/platform-v1-propose-20261118/p0-01-propose-review.md` 也不存在（该目录整个缺失）。

进一步核实（均为只读命令）：

| 检查 | 结果 |
|---|---|
| `find openspec/changes/preserve-recording-analysis-lineage -type f` | 仅 `specs/.DS_Store` |
| `git log --all --oneline -- <change 路径>` | 无任何提交 |
| `git ls-tree -r origin/main` 过滤 `preserve-recording` | 无命中 |
| `git ls-tree -r demo/ai-race-education-coach` 过滤 | 无命中（该分支 HEAD = `f6a1d53`，正是任务书所述的「本地 HEAD」） |
| `~/.Trash` / Time Machine 本地快照 | 无残留 / 无快照 |
| `mdfind -name preserve-recording-analysis-lineage`（全盘 Spotlight） | **只有一处**：本仓库该目录（即本轮新建） |
| `mdfind -name p0-01-propose-review.md`（全盘） | 无命中 |
| `git worktree list` 后逐个检查 3 个附加 worktree | 均无该 Change 目录 |
| 现存文件 mtime | 全部落在 `11-21 19:40–19:44`（本轮写入窗口）；`specs/.DS_Store` 为 `19:20`，早于会话开始，即动手前唯一残留 |
| `output/` 下 propose 目录 | 不存在；`platform-v1-explore-20261118/` 只有 4 个 `.log`，无探索报告 md |

结论：初稿很可能是在 `demo/ai-race-education-coach` 检出上以**未跟踪文件**形式存在，随后该检出被清理或未随仓库迁移，从未提交。任务书提到「当前本地 checkout 曾经包含 Coach 演示分支提交和其他未跟踪文件」，与该推断一致。

**因此本轮实际做的是「按 DEC-013/DEC-014 重建 Propose 工件」，不是「在初稿上修订」。** 改动是纯新增目录内容，没有覆盖或删除任何既有文件。若初稿仍存在于其他机器/备份，请以本报告为口径基准做合并，而不是直接覆盖。

这一点会影响后文两处结论：任务条数（27 项）与验收场景条数（26 项）是重建结果，无法与初稿逐条比对；Notion 上 11-18 记录的「18 项任务、19 项场景、strict 通过」在本工作区无法复核。

---

## 1. 执行摘要

- 交付 `openspec/changes/preserve-recording-analysis-lineage/` 全套 Propose 工件：`proposal.md`、`design.md`（D-01～D-11）、`tasks.md`（27 项，全未勾选）、`acceptance-matrix.md`（26 项，A-01～A-26 连续）、`.openspec.yaml`、六份 Capability Specs Delta。
- 六份 delta 共 **12 条需求 / 55 个场景**，其中 **10 条 ADDED、2 条 MODIFIED**（`Idempotent job submission`、`分析任务归属录制`，两者均逐字保留主规格原有场景）。
- 完成两轮**独立文档复审**（独立只读评审，非自检）：第一轮 10 项（含 3 项实质缺陷），第二轮由负责人预审提出 3 项技术问题 + 2 处规格冲突，均已修复并复验（见 §10）。
- 四项技术补强（T1～T4）全部落到 design + delta + 验收矩阵，且每条结论都有代码位置支撑，不是按字段名推测。
- 三项已批准口径（Q1/Q2/Q3）全部落地。
- `openspec validate preserve-recording-analysis-lineage --strict` → **valid，0 issues**。
- 未修改业务代码、主规格、测试、数据库、模型；`git status` 仅显示本 Change 目录为未跟踪；未提交、未推送、未建 PR、未 Archive。
- 发现 4 项需负责人在 Apply 前知晓的问题，见 §13。

---

## 2. 固定 Git 基线与工作区状态

| 项 | 任务书预期 | 实测 | 判定 |
|---|---|---|---|
| 工作区 | `demo/ai-race-education-coach` | `/Users/tuian/Documents/.../pre-pickleball` | **不同检出** |
| 本地分支 | — | `main` | — |
| 本地 HEAD | `f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb` | `bd136d661bf391104b9193752f7c868878e63a48` | **不同** |
| 远端 main | `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` | `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` | **一致** |
| 本地与远端关系 | — | `git rev-list --left-right --count` = `0 32` | 本地**落后 32 个提交、领先 0**，无分叉 |
| 工作区洁净度（动手前） | — | `git status --porcelain` 空 | 干净 |

关键判断：

1. `f6a1d53` 是 `demo/ai-race-education-coach` 分支的 HEAD，在当前仓库里存在该分支（本地 + `origin/demo/ai-race-education-coach`），但从未包含本 Change 的工件。
2. 本地 `main` 落后远端 32 个提交。**但本 Change 依赖的六份主规格在这 32 个提交中零变更**：
   `git diff --stat bd136d6 d1b74f0 -- <六个 capability 目录>` 输出为空。因此「主规格与 main 一致」这一前提在本轮成立，提案的 ADDED/MODIFIED 基线不受落后影响。
3. 32 个提交里确实改动了一些**其它** capability（`multiview-fused-player-overlay`、`multiview-player-identity-stability`、`structured-heatmap`、新增 `target-subject-provider`），并新增 `research/evidence/baselines/bd136d6/`。这些与本 Change 无交集。
4. 未执行任何 `git reset --hard`、`git clean`、分支切换或覆盖；未删除他人文件。

---

## 3. DEC-013 / DEC-014 承接

| 决策 | 状态 | 本轮如何承接 |
|---|---|---|
| DEC-013（2026-11-18，已批准） | 保持已批准 | 方案 B 不变；范围锁定「服务端核验 + 归一化来源 + 同源复用 + 兼容保留」；只做 Propose |
| DEC-014（2026-11-21，已批准） | 保持已批准，页面未改动 | Q1/Q2/Q3 三条口径逐条落成可测试条款；DEC-014 列出的四项设计细节即 T1～T4 |

未新增、未修改任何决策记录；未把本轮的技术选择写成已批准决策（见 §13-②）。

---

## 4. 四项技术补强：结论与修改位置

### T1 Legacy 完整候选枚举与同源筛选

**核实到的事实**

- `JobStore.find_by_signature`（`backend/app/services/job_orchestration.py:729`）遍历 `self.list()` 后返回**第一条** `{queued, running, succeeded}` 命中，无来源过滤。
- `AnalysisControlPlane.list()` 的排序是 `ORDER BY COALESCE(updated_at, created_at) DESC, created_at DESC, job_id DESC`。排序**确定**，但首选键 `updated_at` **随状态推进变化** → 同批候选的选择会随任务推进而漂移。任务书问的「选择顺序是否稳定」，答案是：单次调用确定，跨时间不稳定。
- 无分页、无数量限制；`analysis_jobs` 只有两个索引（`analysis_control_plane.py:76-84`），**没有签名索引**，枚举必然是 payload 全表扫描。
- 签名包含完整 metadata（`job_orchestration.py:489`）→ 来源若走 metadata，就进入缓存身份。
- 本地 `analysis_control.sqlite3` 实测 58 个 Job：**15 个既无 `recording_session_id` 也无 `capture_take_id`（25.9%）**；**8 组签名各对应 2 个 Job**，其中存在「同 Session 同 Take、一个 `canceled` 一个 `succeeded`」的真实配对。

**设计结论**（design D-01/D-02/D-03）

1. 新增只读 `find_all_by_signature()`，**不按状态过滤**地收全候选；`find_by_signature` 复用它取首条，避免两条路径给出不同答案。
2. 选择分两步且顺序不可交换：**先按来源判资格，再按状态与不可变字段选**。理由：若先用状态筛掉 `failed/canceled/interrupted` 再判来源，会把「因状态看不到」误判成「没有任何候选」（本机 24 个非 succeeded 任务会被静默排除）。
3. 排序键改为不可变的 `(createdAt DESC, id DESC)`，禁用 `updated_at`。
4. 来源快照**不进入**签名（D-01），否则「同签名、异来源」不可构造，T1 的核心场景无法测试也无法实现。

**修改位置**：`design.md` D-01/D-02/D-03；delta `analysis-job-orchestration`（ADDED `任务来源快照与计算签名分离`、ADDED `同签名候选的完整枚举与稳定选择`、MODIFIED `Idempotent job submission`）；矩阵 A-11/12/13/15。

### T2 Take 唯一性与查询异常语义

**核实到的事实**

- `get_capture_take_by_source`（`backend/app/services/capture_take_service.py:127`）返回 `.first()`：**无法区分 0 / 1 / 多 / 异常**，与任务书担心的一致。
- 模型层有 `UniqueConstraint("source_session_type","source_session_id", name="uq_take_source")`（`models/capture_take.py:41`），本机 `backend/data/app.sqlite3` 的 `sqlite_master` 实测包含该约束；211 条 take 无重复来源。
- 但 `_ensure_capture_storage_columns`（`backend/app/database.py:80-127`）**只补列不补约束**，且 SQLite `create_all` 不会给已有表追加约束 → **不能假定历史库都有它**。
- `capture_tracks.video_id` 可空（`models/capture_track.py:72`），本机 134 条 track 中 **110 条为 NULL（82%）**。
- 已有只读适配可复用：`SyncAnchorAssetService._registered_inputs`（`services/sync_anchor_service.py:126`）从 `recording_session.json` 读 `registered_video_ids` + `camera_slots`，无需新表。

**设计结论**（D-04）

四态解析：`none` / `unique` / `ambiguous` / `unavailable`。仅 `none` 允许 session-only；`ambiguous` → 409；`unavailable` → 503。用 `limit(2)` 有界读取判定，不依赖 DB 约束；异常必须显式转 `unavailable`，禁止 `except: pass`；`video_id` 为空**不构成**冲突。

**修改位置**：`design.md` D-04；delta `recording-analysis-bridge`（ADDED `Take 解析的四态语义`、`录制来源的服务端归属核验`）；矩阵 A-08/09/10/14。

### T3 camera_slot 单摄与双摄语义

**核实到的事实**（按当前代码，不按字段名推测）

- `AnalysisUploadMetadata.camera_slot: Literal["cam_1","cam_2"] | None = None`（`schemas/analysis.py:174`）→ **可省略，无默认值**。
- `AnalysisJobCreate.camera_slot` 可空（`:268`）；`AnalysisJobSummary.cameraSlot` 可空（`:366`）。
- `cam_1/cam_2` 在系统中有三重身份：`CaptureTrackSlot` 枚举、双摄 `viewId` / `JointViewInput.camera_slot`、`SourceJobRef.cameraSlot`。**都不是**物理相机身份。
- 物理身份另有字段：`CaptureTrack.camera_id`、`CameraSlotConfig.camera_id`、请求侧 `cameraId`。
- 单摄轨道由 `CaptureTrackSpec(slot="cam_1", ...)` 硬编码创建（`camera/session_service.py:297`、`:905`）→ 单摄的 `cam_1` 是**轨道创建产物**，不能反证相机身份。
- 既有绑定校验已存在：`multiview_coordinator.py:101-108`（scene 标定的 camera_id/video/图像尺寸）、`web_sources.py:92-104`（登记 slot 对应 video）。
- **一处实施期陷阱**：`web_sources.take_context` 要求 `len(status.provenance) == 2`（`web_sources.py:27`），即 Modular 的 Take 路径**只接受双摄 Take**。单摄 Take 若误接会得到 `authoritative_sync_required`。

**设计结论**（D-06）

单摄保持可选、不补默认值；显式传入合法 slot 时按 Take 登记核对 video，不一致 → 409；双摄判定逻辑**一行不改**；`camera_slot` 永远不能单独证明来源（必须至少同时满足 Session + Video）；单摄走新的四态解析，**不经过** `take_context`。

**修改位置**：`design.md` D-06；delta `library-analysis-start`（ADDED `分析创建请求的来源契约`）、`recording-analysis-bridge`；矩阵 A-16/17/18。

### T4 内部自动分析可信入口

**核实到的事实**

`stop_session`（`camera/session_service.py:396`）的实际顺序：

```
停 FFmpeg → register_recording(video_id) → gate(auto_analyze_after_stop and video_id)
→ gate(rally_context_enabled) → _trigger_analysis(:459) → 构造 completed 会话
→ SESSIONS[id]= & _persist → write_capture_metadata
```

即：**分析创建发生在 `SESSIONS[]` 更新与 `_persist` 之前**，此刻内存里仍是 `status="recording"`、`video_id=None`，磁盘 JSON 还是旧快照 —— 任何「重新读 Session 再核验」的实现都会在此失败。任务书的判断成立。

`_trigger_analysis`（`:835`）组装的 metadata **不带 `recording_session_id`**（只有 `capture_take_id`、`session_dir`）。由于 metadata 进签名，这类自动任务的签名与后续同源请求**必然不同** → 永不命中复用（T1 的「不必要的重复计算」由此产生），且任务在素材历史里无可核对来源。

另：来源核验今天只存在于 Modular 路径（`analysis_runtime/service.py:34` → `verified_metadata`），`legacy_v1` 路径**零核验**。

**设计结论**（D-07）

`TrustedRecordingSource`（frozen dataclass，字段含 `issued_by="session_stop"`）**只由录制停止服务构造**，以 **keyword-only 参数**传入 `create_analysis_job(payload, *, trusted_source=None, db=None)`：

- 不进 `AnalysisJobCreate`，不出现在任何 HTTP schema；
- 不接受 `metadata.trusted` / URL / header / `session_dir` 任何外部信号；
- 仍走同一套 Take 四态与 Track/Video 一致性核验；
- 保留既有 `try/except`：失败只记日志，`job_id=None`，停录/落盘/元数据照常；
- 顺带补齐 metadata 的 `recording_session_id` —— 这是修复「自动任务与同源请求签名永不相等」的必要条件，且不改签名算法。

**修改位置**：`design.md` D-07；delta `recording-analysis-bridge`（ADDED `内部自动分析的可信来源上下文`）；矩阵 A-20/21/22/23。

---

## 5. Q1–Q3 实施口径落实

### Q1（409 + machine code，兼容历史 400）

现状实测：`source_ownership_mismatch` **已经存在**（`web_sources.py` 三处），但被 `routes_analysis.py:238` 映射成 **400**（只有 `plan_preview_stale` 走 409）。所以 Q1 是**状态码映射改造 + 前端解析层改造**，不是新造错误码。

落地：

- 后端：`{plan_preview_stale, source_ownership_mismatch}` → 409；错误体沿用 `{code, message, details}` + `redact_public_strings`。**只发 409，不双发 400**。
- 前端：`AnalysisApiError`（`src/services/analysisClient.ts:159`）目前只有 `status` + `backendDetail`（JSON 字符串，`:475` 处把 `{code,...}` 整体 `JSON.stringify`）—— **无结构化 code**。设计要求增加 `errorCode` / `errorDetails`，按 code 分支，400 与 409 进同一提示，其他 400 落默认分支。
- 备注：`zod ^4.6.5` 已在 `package.json`（此前「前端零 schema 校验」的旧结论不再成立）。

### Q2（保守新建 vs 拒绝创建）

写成两条互斥、可同时通过测试的判据（design D-03）：

| 情形 | 处置 | 矩阵 |
|---|---|---|
| A. 请求来源已验证，旧候选来源/签名/Take 等价不可证明 | 新建独立 Job，旧 Job 原样保留 | A-12 |
| B. 请求自身来源缺失/不存在/不匹配/不可访问 | 400 / 404 / 409 / 503 拒绝 | A-04～A-08 |

显式写入「禁止用新建 Job 绕过 B 类验证」。A-12 与 A-04～A-08 必须**同时**通过，才说明边界没被混淆成一端。

### Q3（E2b 执行安排）

写入 `design.md` D-10 + `tasks.md` 7.2/7.3 + 矩阵 A-24：QA Agent、隔离本地浏览器、真实前后端、临时 SQLite、临时存储根、合成夹具、不碰生产库/原始视频/真实相机、证据（请求响应原文 + DB 查询 + 浏览器记录）、负责人审阅。**本轮不执行 E2b**；E3 仍需单独授权。

---

## 6. Legacy / Modular 任务复用规则（收敛后）

判定的唯一表述：

> 可复用 = 签名等价 **且** 来源等价 **且** 状态 ∈ {queued, running, succeeded}

- **签名等价**：`inputSignature` + `configSignature` 逐字相等。签名构成**不改**（缓存身份冻结）。
- **来源等价**：`sourceSnapshot` 逐字段相等，三层（Session / Video / Take）任一不可证明即不等价（D-03）。
- **状态**：只决定「能否复用」，不参与「是否同源」。`interrupted`/`failed`/`canceled` 沿用既有不可复用语义（本机 24/58 属此类）。
- **无合格候选** → 新建，旧 Job 不改写、不回填。
- **`requestNewVersion=true`** → 跳过复用直接建新版，保留 `previousJobId` 语义。
- **普通 Upload**：`provenance=none` 与 `provenance=none` 之间按既有幂等语义复用。
- 来源未知的历史任务（本机 15 个）**不得**被声明了录制来源的请求复用，也不得被回填。

Modular 侧额外锁定：`plan_hash`、`ArtifactStore` 节点发布记录与缓存键**完全不变**；来源只作用于 Job 复用层，不下沉到计算缓存。

---

## 7. 六份 Specs Delta 变更说明

| Capability | 变更 | 新增需求 | 场景数 |
|---|---|---|---:|
| `recording-analysis-bridge` | ADDED ×4 + **MODIFIED ×1** | 录制来源的服务端归属核验；Take 解析的四态语义；来源错误的对外契约；内部自动分析的可信来源上下文；**MODIFIED `分析任务归属录制`**（字段可空 vs 必填） | 23 |
| `analysis-job-orchestration` | ADDED ×2 + **MODIFIED ×1** | 任务来源快照与计算签名分离；同签名候选的完整枚举与稳定选择；**MODIFIED `Idempotent job submission`** | 17 |
| `library-analysis-start` | ADDED | 分析创建请求的来源契约（单摄可省略 slot、默认视图不是来源身份） | 5 |
| `frontend-analysis-mode-creation` | ADDED | 来源错误的 machine code 解析（400/409 同分支） | 4 |
| `analysis-task-management` | ADDED | 来源不可证的历史任务保持可读 | 3 |
| `library-item-workspace` | ADDED | 素材历史按同源收拢 | 3 |
| **合计** | **10 ADDED + 2 MODIFIED** | **12 条需求** | **55** |

未新建 Capability；未修改 `openspec/specs/` 任何主规格；未使用 `skip_specs`。

**关于唯一一处 MODIFIED**：`Idempotent job submission` 的既有语义是「同签名即复用」，与「必须同源」直接冲突，只 ADD 不 MOD 会留下自相矛盾的规格。因此采用 MODIFIED，并**逐字保留原 6 个场景**后再追加 2 个（`签名相同但来源不同`、`无来源请求与无来源候选`）。这一做法正是为了规避本仓库已发生过的事故类型（见 §12）。

---

## 8. tasks.md 与验收矩阵变化

**tasks.md**：7 组、**27 项、全部未勾选**（`grep -c '^- \[ \]'` = 27，`'^- [x]'` = 0）。分组 5/3/4/4/3/5/3。

- 18 项基线粒度 + 6 项 `[新增]`（DEC-014）+ 3 项 `[新增]`（两轮复审补充），每条注明新增原因：
  - 1.3 Take 四态与空 video 单测
  - 1.4 来源快照落盘、`fingerprint` 冻结、旧 payload 读作 `unknown`（复审补：A-01/A-03/A-09 都断言该字段，原清单无实现项）
  - 1.5 产物定位解析与 `session_dir` 语义（复审补：D-11 要求，原清单无实现项）
  - 3.3 异源首条不遮挡同源 / 多同源稳定顺序
  - 3.4 无来源不复用 / 签名不等价 / Upload 保持
  - 4.3 停录顺序与降级（快照未落盘、创建抛错）
  - 4.4 伪造内部参数无效 + gate 开/关
  - 5.3 默认视图不能充当来源身份 + 双摄绑定不一致拒绝
  - 6.5 素材历史按同源收拢（复审补：`library-item-workspace` 有 3 条需求却无实现项）
- 未把任何未来实施任务标成完成；QA Agent 的 E2b 职责与负责人审阅写在 7.2/7.3。

**acceptance-matrix.md**：**26 项，A-01～A-26 连续无缺号**；19 项基线 + 5 项 DEC-014 增补（★）+ 2 项复审补入（A-25 素材工作区、A-26 路径与来源一致性）。

覆盖核对（脚本统计）：27 项任务中 **26 项**被至少一个场景在「任务」列显式引用；未引用的 `7.1` 是 E1/E2a 的**执行任务本身**，其覆盖由「级别」列共同构成，已在矩阵末尾说明。

---

## 9. 向后兼容性分析

| 维度 | 结论 |
|---|---|
| 计算缓存身份 | `inputSignature` / `configSignature` / `plan_hash` 逐字不变；来源快照在签名外（D-01） |
| 历史 Job | 不改写、不回填、不删除；缺 `sourceSnapshot` 视为「来源未知」，读取容错 |
| 普通 Upload | 仍是合法无来源路径；与无来源候选按既有幂等复用 |
| 旧录制无 Take | 查询成功且零条时允许 session-only（A-09） |
| 旧自动分析入口 | 保留；行为增强为带来源，失败降级语义不变（A-20/21） |
| 双摄 | A/B 机位、同步锚点、Parent/child 可见性、`validate_binding` 全部不改（A-18） |
| 单摄 `camera_slot` | 仍可省略；**未**变成必填（A-16） |
| 旧 Modular 客户端 | 读 400 与新 409 同 code 同分支（A-19）；新后端不再发 400 |
| 数据库 | 无 DDL、无迁移、无索引；`sourceSnapshot` 落在既有 `analysis_jobs.payload_json` |
| 回滚 | 回退代码即可；已写入的快照对旧代码是未知字段，`_model()` 容错 |
| 前端 | 新增错误字段为增量；旧调用方不受影响 |

---

## 10. OpenSpec strict 结果

环境：OpenSpec **1.16.0**（`/opt/homebrew/bin/openspec`）。

```
$ openspec validate preserve-recording-analysis-lineage --strict
Change 'preserve-recording-analysis-lineage' is valid
```

结构化：

```
$ openspec validate preserve-recording-analysis-lineage --strict --json
items: 1  passed: 1  failed: 0  issues: []
```

delta 解析（`openspec show --deltas-only`）：**11 条 delta，10 ADDED + 1 MODIFIED**，分布与 §7 一致。

全量：

```
$ openspec validate --all
Totals: 219 passed, 1 failed (220 items)
```

唯一失败为**既有** active change `restore-confirmed-four-player-joint-analysis`，3 条 ERROR 均为「MODIFIED 块漏抄主规格已有场景」（`身份只读 canonical Player_N` 漏 `身份标签统一`；`team 语义与槽位语义单一事实源` 漏 2 个；`系统暴露结构化热力图数据` 漏 1 个）。该目录本轮**未被触碰**（`git status` 可证），属既有问题，**未修**（不在授权范围）。

按任务书 §8 的 12 项检查逐条对照：

| # | 检查项 | 结果 |
|---|---|---|
| 1 | Change 结构 | 通过（`.openspec.yaml` + proposal/design/tasks/acceptance-matrix/specs） |
| 2 | Proposal 完整性 | 通过（Why / What Changes / Capabilities / Impact，含非目标） |
| 3 | Design 一致性 | 通过（D-01～D-11 与 delta、矩阵三方对齐） |
| 4 | Tasks 依赖 | 通过（T1→T2/T3→T4→T5→T6→T7，27 项全未勾选） |
| 5 | 六份 Specs Delta | 通过（6/6，无新 Capability） |
| 6 | Requirement / Scenario 格式 | 通过（strict 0 issue） |
| 7 | Scenario 可测试性 | 通过（每条含 WHEN/THEN 与可观测断言；A-13 断言「重启后仍一致」） |
| 8 | 验收矩阵覆盖 | 通过（26 场景，26/27 任务被显式引用，1 项执行任务已说明） |
| 9 | 相对链接 | 通过（工件内无跨文件相对链接引用） |
| 10 | 决策与文档一致性 | 通过（Q1/Q2/Q3 逐条可追溯；DEC 未被改写） |
| 11 | 不必要的新 Capability | 无 |
| 12 | 未授权行为/范围扩张 | 无（见 §12） |

### 独立文档一致性复审

由独立只读评审（非自检）对 7 份工件做交叉审查，并与主规格 `Idempotent job submission` 逐场景比对。结论：**发现 10 项，已全部修复**；MODIFIED 块的 6 个既有场景**无遗漏**。修复后 `--strict` 仍为 valid（0 issues）。

| # | 严重度 | 问题 | 修复 |
|---|---|---|---|
| 1 | 高 | 「同一视频、两个不同录制会话 → `inputSignature` 相等」不可满足：metadata 含 `recording_session_id` 且已在签名内 | 改为「附带/不附带来源快照 → 签名相等」，并新增「metadata 内的来源声明照旧参与签名」场景，禁止靠剥离 metadata 改签名 |
| 2 | 高 | `library-item-workspace` 的 3 条需求在任务与验收矩阵中均无覆盖 | 新增任务 6.5 与场景 A-25 |
| 3 | 中高 | D-07 要求内部路径做 Track/Video 核验，但核验依赖尚未落盘的 `recording_session.json` → 合法内部来源会被 409 误拒 | D-07 第 4 条改为「以 `TrustedRecordingSource.video_id` 为事实源，仅当快照已含该 video 才交叉核对」 |
| 4 | 中 | 「只带 slot → 400」让 `camera_slot` 事实上承担了来源申报语义，与 D-06「slot 不是来源身份」相反 | 改为按无来源（Upload）处理、slot 不写入快照、不返回 400；A-17 与 `library-analysis-start` 场景同步改写 |
| 5 | 中 | `sourceSnapshot` 落盘、`fingerprint` 冻结、旧 payload 容错无对应任务 | 新增任务 1.4 |
| 6 | 中低 | 历史缺字段任务与「显式无来源」被合并为 `none`，导致普通 Upload 可复用来源不可证的历史 Job | `provenance` 增加 `unknown`；`unknown` 与任何值不等价（含自身） |
| 7 | 中低 | delta 说「来源等价 = 逐字段比对」，D-03 还要求复核候选登记事实 | delta 统一为「逐字段相等 + 候选登记仍可核实」 |
| 8 | 低 | 「两条路径不会给出不同答案」表述不实（状态过滤与来源过滤必然可能不同） | 改为「共用枚举与比较器，但 `find_by_signature` 不再作为复用判定入口」 |
| 9 | 低 | D-03 交叉引用写成「见 D-07」 | 改为「见 D-06」 |
| 10 | 低 | A-11 断言「日志记录跳过原因」但无需求/任务支撑 | 写入任务 3.2 |

第一轮修复带来的计数变化：需求 11 条不变、场景 48 → 49、任务 24 → 26、验收矩阵 24 → 25。

### 第二轮：负责人预审（3 项技术问题 + 2 处规格冲突）

| # | 问题 | 采纳与修复 |
|---|---|---|
| R1 | 「metadata 已在签名内 → 同签名异来源不可构造」的推论过强：顶层 `recordingSessionId`/`cameraSlot` **不在** `input_payload` 内，历史数据中两处来源可以互相矛盾 | **采纳，原判断有误**。D-01 增加「权威字段规则」与两字段关系；D-03 增加候选侧解析顺序（两处不一致 → 判不可证明，不任选其一）；A-11 改为构造真实异常（候选 A 的 metadata 与请求同、顶层冲突；候选 B 两处均同；两者签名相同 → 必须跳过 A、命中 B）；新增 delta 场景「顶层与 metadata 声明不一致的候选不可复用」 |
| R2 | Take 唯一性需在 design 中落到具体查询接口与测试 | 已核对 D-04 与任务 1.3：有界 `limit(2)` 判定四态、异常 → 503、显式不依赖 `uq_take_source`；确认全文无「只依赖 `get_capture_take_by_source`」的残留表述 |
| R3 | 内部自动分析的存储路径与签名一致性（`session_dir` 入签名、内部可信不能只活在进程内、历史 Job 可读） | **采纳为新决策 D-11**：`session_dir` 继续入签名但不作来源/信任判据；内部写入路径来自服务端解析；产物定位 Take → Session → payload 三级；Worker 重启只凭持久化关系恢复；历史读取路径不变。新增任务 1.5 与场景 A-26 |
| S1 | 主规格 `分析任务归属录制` 写「`AnalysisJobCreate` MUST 包含 `camera_slot`」，与「单摄可省略」冲突 | **采纳**。新增 MODIFIED `分析任务归属录制`：明确「字段存在 ≠ 必填」、`camera_slot` 不得改为必填、新增「单摄省略机位仍合法」场景，并完整保留原 4 个场景 |
| S2 | 「新单摄 Job 必须包含已核实 Take」与 session-only 兼容冲突 | 复核后确认**本版无此表述**：`录制来源的服务端归属核验` 明确「零 Take 且 Session↔Video 可核实 → 允许 session-only」。无需修改，记录备查 |

第二轮计数变化：需求 11 → **12**、场景 49 → **55**、任务 26 → **27**、验收矩阵 25 → **26**、MODIFIED 1 → **2**。

**strict 通过只证明提案结构有效，不证明代码已实现或行为已验证。**

---

## 11. Git 文件范围审计

```
$ git status --porcelain
?? openspec/changes/preserve-recording-analysis-lineage/

$ git diff --check
(无输出，exit 0)
```

| 审计项 | 结果 |
|---|---|
| 变更文件清单 | 仅 `openspec/changes/preserve-recording-analysis-lineage/`（7 个文件 + 6 个 spec 目录）与 `output/platform-v1-propose-20261121/`（本报告） |
| 是否误改 main 主规格 | **否**（`openspec/specs/` 零变更） |
| 是否误改业务代码 | **否**（`backend/`、`src/` 零变更） |
| 是否误改测试实现 | **否** |
| 是否误改数据库/模型文件 | **否**（仅只读查询 `sqlite_master` 与计数） |
| 是否混入 Coach 分支变更 | **否**（未切分支，未带入 `demo/ai-race-education-coach` 任何提交） |
| 空白/行尾错误 | `git diff --check` 干净 |
| 提交 / 推送 / PR | 均未执行 |

注：`openspec/changes/preserve-recording-analysis-lineage/specs/.DS_Store` 是动手前就在的 macOS 残留；`.DS_Store` 已被 `.gitignore` 第 3 行忽略，不会进入版本库，故未删除他人文件。

---

## 12. Notion 更新与读回证据

| 页面 | 操作 | 证据 |
|---|---|---|
| 10｜OpenSpec 能力划分与首批提案索引（`414f6025…8333bf`） | 顶部新增「2026-11-21｜P0-01 Propose Finalization 已完成，待负责人最终 Review」小节（三项决定落实表 + 四项补强 + 工件路径 + 校验结果 + 待确认项） | 检索读回命中：`内部可信入口：TrustedRecordingSource frozen dataclass`、`当前阶段：Propose 主体已完成；四项…`，timestamp `2026-11-21T11:45` |
| 同上 | 状态行改为「四项技术补强与 strict 复验均已完成，待负责人最终 Review」；候选表中该行改为「**Propose Finalization 已完成，待负责人最终 Review**（DEC-013 / DEC-014）」 | 同上；表格行替换无 `no_match` 警告 |
| DEC-014（`41ff6025…5b53`） | **未写入** | `评审状态 = 已批准`，`page_last_edited_at = 11:28:32`（与首次读取同值），证明本轮未改 |
| DEC-013（`41cf6025…b5db`） | **未写入** | 首次读取即 `评审状态 = 已批准`；本轮无任何写操作 |
| PB-027 / PB-028 / PB-029 | 仅写 `OpenSpec Change` 属性 = `preserve-recording-analysis-lineage` | 三次属性写入均返回 page_id、无警告；`状态` 字段未出现在写入负载中，保持原值 `待验收` |

读回核验清单：

| 项 | 结果 |
|---|---|
| DEC-014 仍为已批准 | ✅（属性未变，页面未编辑） |
| DEC-013 仍为已批准 | ✅（本轮未写入） |
| P0-01 Propose 已完成最终收口 | ✅（索引页新增小节 + 状态行已更新，检索可证） |
| P0-01 等待最终 Review | ✅（文案明确「待负责人最终 Review」） |
| P0-02 仍仅 Explore | ✅（索引页原文未改：「Explore 获授权」） |
| PB-027～029 状态未被改变 | ✅（未写入状态字段） |
| Apply 未授权 | ✅（索引页与 DEC-014 均保留「未授权 Apply」表述） |

**说明（诚实标注）**：Notion fetch 有 15 分钟缓存，PB 三页在缓存窗口内重读会返回写入前的快照，因此这三页的「读回」以属性写入的成功回执为准，未做二次 fetch。索引页改用检索读回（时间戳刷新至 11:45），避免缓存误导。

---

## 13. 尚未解决的问题

**① Propose 初稿缺失（最高优先级）**
本工作区无任何初稿痕迹（文件、git 历史、分支、回收站、快照均无）。本轮为重建。若初稿在别处存在，其 18 项任务与 19 项场景的原始编号可能与本文不一致，合并时需人工对齐，不能直接覆盖。

**② 来源身份口径需负责人确认（已按预审意见修正）**
原推论「metadata 已在签名内 → 同签名异来源不可构造」**不成立**：`input_payload` 只含 `metadata`，顶层 `recordingSessionId`/`cameraSlot` 不在签名内（`job_orchestration.py:490-500`），两处来源可以互相矛盾。现口径：来源快照为唯一权威；无快照时读顶层与 metadata 两处声明，**不一致即判不可证明、不任选其一**。需要负责人确认的是「双源不一致时保守跳过」这一取舍，而不是「是否新增字段」。

**③ 既有 change 的 strict 失败**
`restore-confirmed-four-player-joint-analysis` 的 3 条 MODIFIED 漏抄场景错误仍然存在，会让 `openspec validate --all` 长期显示 1 failed。不在本轮授权内，未修。它会掩盖「全量是否真的干净」这一信号，建议单独立项清理。

**④ 本地 main 落后 32 个提交**
本 Change 依赖的六份主规格在这 32 个提交中零变化，故不影响本轮结论。但 Apply 前应先把本地对齐到 `d1b74f0`（或更新基线）再动手，否则实施会基于过期代码。

**⑤ 两处实施期陷阱（已写入设计，但需在 Apply 时以测试锁死）**
- `web_sources.take_context` 只接受 2 路 provenance（双摄）。单摄误接会报 `authoritative_sync_required`。
- `analysis_jobs` 无签名索引，候选枚举是 O(N) payload 扫描（当前 N=58）。N 进入 10^4 量级需另立 change 加索引。

---

## 14. Apply 前必须知道的风险

1. **复用率会下降，不会上升。** 这是 Q2 的刻意选择：宁可多建独立 Job，也不复用来源不可证的任务。单摄 CPU 推理慢，用户等待会变长。收益是血缘可信。
2. **来源核验前置到创建路径后，原本「总能创建成功」的请求会开始返回 400/404/409/503。** 若前端未同步上线，用户会看到通用错误（可接受降级，不会误判成功）。
3. **`stop_session` 是热点路径**（`camera/sync_recorder_service.py` 有 12 处静默异常吞噬的先例）。改这里必须保证「自动分析失败 → 停录仍成功」，A-21 就是为此设的门。
4. **不得用「放宽来源匹配」换复用率。** 一旦为了让测试通过而放宽 L1/L2/L3 任一层，本 Change 的核心价值即失效，且 A-11/A-15 会同时变成假绿。
5. **MODIFIED 的整块替换语义**：`Idempotent job submission` 归档时会整块替换主规格。若后续再改这一条，必须继续逐字保留既有场景 —— §10 那个失败案例就是漏抄的后果。
6. **E2b 不是可选项。** 但它是 Apply 之后的事；本轮不执行，也不得以「本轮 strict 通过」代替 E2b。

---

## 状态确认

| 项目 | 状态 |
|---|---|
| Explore | 完成（基线 `d1b74f0`，本轮未重跑） |
| Propose | **完成，提交最终 Review（本工作区为重建，见 §0）** |
| OpenSpec strict | **通过（1 valid / 0 issues）** |
| Review | 待负责人最终确认 |
| Apply | **未授权** |
| Verify | 未开始 |
| Archive | 未开始 |
| E1 / E2a / E2b | **未执行** |
| E3 | **未授权** |
| 业务代码 | 未修改 |
| 数据库 | 未迁移 |
| 原始视频 | 未修改 |
| 模型 | 未修改 |
| 测试实现 | 未修改 |
| Git Commit | 未提交 |
| GitHub Push | 未执行 |
| PR | 未创建 |
| Merge | 未执行 |

本轮到此停止。未进入 Apply，等待负责人阅读本报告并明确批准。
