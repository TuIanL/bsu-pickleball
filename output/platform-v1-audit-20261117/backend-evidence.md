# Platform V1 后端、领域与 QA 核验依据

日期：2026-11-17（America/Los_Angeles）。本稿为本轮专业角色审计输入，未代表负责人验收或架构批准；任务状态以 Notion 为准。

## 1. 证据边界与版本

- 正式平台基线：GitHub `main@d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`，由主 Agent 通过 GitHub 连接器核验。
- 当前工作目录：`demo/ai-race-education-coach@f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb`。它含教学 Demo 分支内容，缺少 main 新增的 `research_evidence` / Target Subject Provider / CI 修复，不能把这些本地缺失报告为平台缺失。
- 本文列出的核心采集、领域、JobStore、Worker、modular 文件在两版本间一致（对 `git diff --stat f6a1d535 d1b74f0 -- backend` 复核）；CI 按 main 引用。
- main 后端源码通过 `git archive` 只读提取到 `/private/tmp/platform-v1-main-d1b74f0/backend`；未切换分支、未修改 GitHub、业务代码、模型或媒体。
- 数据库摘要是**当前本机数据快照**，并非 main 内的受版本管理数据，也不是场馆资产总量或线上部署状态。使用 Python 标准库 SQLite `mode=ro` + `PRAGMA query_only=ON` 读取，没有启动应用或调用 `init_db`。原始数据未清理、未迁移。
- 本仓库未发现适用 `AGENTS.md`。未创建/Apply/Archive OpenSpec Change。

## 2. 直接结论

1. 平台已具备 Camera 注册/探测/预览、单/双摄采集、FieldSession/Take/Track/Segment、Video 登记、Job 控制面与 Worker、同步标定、结果与报告机制。V1 工作应连接和加固已有能力，不应另建一套媒体服务或重做采集。
2. 视频上传和采集最终已经共用 `VideoMetadata` / `VideoService`、`/api/analysis/jobs`、JobStore / Worker。真正的输入差异是：上传只登记 Video；现场采集另有 Session/Take/Track、同步、时间侧车和归档关系。当前缺少可验证的**预录双摄导入到已有业务对象的正式适配契约**。
3. 内容 Asset、登记 Video、机位使用 CaptureTrack、冻结 SourceSnapshot 是不同身份；不能把相同 SHA 文件合并成一条机位使用关系。main 既有 research_evidence 的内容身份机制应复用，modular SourceSnapshot 已把媒体、PTS、view、camera、video 纳入来源身份。
4. legacy_v1 与 modular_v1 共用控制面、任务 API、Worker；不是两套互不相干的任务系统。multiview 是分析输入/编排维度；late_fusion_v1 和 joint_tracking_v2 是 legacy 多视角执行模式，不能与 modular_v1 混为一类。没有证据支持本轮直接废弃任何引擎。
5. 本地库存在可复核的引用异常；应先分类与生成修复计划，不能直接加严格 FK、合并数据库或批量重写路径。
6. 本轮 main 隔离验证合计 **193 passed / 1 skipped**。这是源码单元及部分后端 API 集成证据；未执行真实设备采集、全片 AI 推理、前后端浏览器联调或场馆云边端到端验收。

## 3. 当前存储职责与对象事实

| 对象 | 已有实现/位置 | 当前身份和关键关系 | 证据 |
|---|---|---|---|
| Camera | `data/cameras/{camera_id}.json` + 内存缓存 | camera_id为注册表键；独立于cam_1/cam_2；支持改ID，尚不能等同不可变物理序列号 | `camera/camera_registry.py:2,55,141`; `camera/models.py:21` |
| Video / Media登记 | uploads目录的 `{video_id}.json` + VIDEOS内存缓存 | 随机 video-/rec- ID、文件路径、source、显示信息；没有SHA、PTS、Camera或Take外键 | `schemas/video.py:16`; `services/video_service.py:55,115,145,211` |
| FieldSession | app.sqlite3 / field_sessions | planned/live/completed/archived；场次与采集方案信息 | `models/field_session.py:36,43`; `services/field_session_service.py:24` |
| CaptureTake | app.sqlite3 / capture_takes | FieldSession FK，source_session_type + source_session_id唯一，storage_root/session_dir/storage_status，revision | `models/capture_take.py:41,44,50`; `services/capture_take_service.py:57,254` |
| CaptureTrack | app.sqlite3 / capture_tracks | Take FK，(Take,slot)唯一；camera_id、role、slot、analysis_role、video_id、offset/sync_quality、timing_sidecar | `models/capture_track.py:47,50,55,60,72,84` |
| CaptureSegment | app.sqlite3 / capture_segments | Take FK、自引用parent；原始时间/人工修正时间分别保存；编辑版本、来源和标注/切分run关联 | `models/capture_segment.py:46,57,63,73,76,103` |
| MediaFragment | app.sqlite3 / media_fragments | Track/Take字符串引用，无声明FK；fragment_index唯一；断录、分片与take偏移 | `models/media_fragment.py:23,26,31` |
| TrackFinalization / TimelineSpan | app.sqlite3 | manifest_hash幂等合并；Take时间映射到输出MP4时间；字符串引用，无声明FK | `models/track_finalization.py:20`; `models/track_timeline_span.py:11`; `camera/capture_finalizer.py:292` |
| RecordingSession / SyncRecordingSession | 录制会话JSON/manifest（兼容字段） | session_id、take_id、Video ID，双摄额外按slot登记多个Video与merge状态 | `camera/models.py:96,238`; `camera/sync_recorder_service.py:1778,1882` |
| 人员名册/分析上下文 | app.sqlite3 中 snapshots/context_sets，entries_json | 当前是按take/video owner和job冻结名册，不存在通用运动员账户数据库的证据；不得把P1等分析身份等同真实用户账号 | `models/rally_context.py:107,131`; `services/mock_analysis.py:312` |
| 单视角Calibration | calibrations/{calibration_id}.json | 独立ID + video_id，投影与质量信息；不是通用SQL Calibration表 | `services/calibration_service.py:141,224`; `schemas/calibration.py:68` |
| 双摄Synchronization | take/timeline 下 sync_anchor_draft.json、sync_anchors.v1.json、sync_calibration.json、sync_anchor_confirmation.json及history/revision-* | 当前媒体/时间侧车来源指纹、revision和确认；局部源PTS与跨摄同步是两个维度 | `services/sync_anchor_service.py:32,112,173,413`; `models/capture_track.py:84` |
| 场景/双摄Calibration | take目录下JSON版本 | scene revision需与take、views等来源一致；预检读取指定revision | `services/multiview_coordinator.py:209,236,252` |
| AnalysisJob | analysis_control.sqlite3 / analysis_jobs | job_id、canonical状态、worker lease、payload_json；jobs/*.json为兼容快照/导入，不是与SQLite平级的双主状态源 | `services/analysis_control_plane.py:44,205`; `services/job_orchestration.py:520,543,552` |
| AnalysisArtifact / Source / Plan | 既有control库模块表+文件系统 | modular有来源/模型/计划/节点尝试/产物/缓存/依赖边；legacy主要以Job路径和Result.artifacts引用 | `analysis_runtime/artifact_store.py:21`; `schemas/pipeline.py:41` |
| Result / Report | JSON及产物文件，路径由StorageService解析 | Result与Report属于Job产物，不存在独立通用Result/Report SQL业务表的证据 | `services/mock_analysis.py:450,557,567`; `services/storage_service.py:465` |
| Research evidence | main既有manifest/index能力 | `a_` + SHA256前12位内容身份与location/group；保留科研结论、重复位置，不替代业务Track与Job身份 | main `research_evidence/identity.py:43,54,71`; `research_evidence/importers.py:204,259` |

补充：`StorageService`已支持 `<session_dir>/analysis/<job_id>`、旧outputs路径和 `_degraded/<job_id>` 存储降级；离线位置的原始引用应保留。见 `services/storage_service.py:97,160,181,204,253`。既有处理器的存储解析可能创建标记或目录，因此本轮只直接读取文件与SQLite，没有通过这些业务read入口盘点。

## 4. 当前实际 ER（含跨存储逻辑引用）

下面实线标注ORM声明FK；虚线是应用/JSON引用，不能视为数据库强约束。实际表字段/FK与行数详见 `database-readonly-schema.json`。

```mermaid
erDiagram
  FieldSession ||--o{ CaptureTake : "ORM FK field_session_id"
  CaptureTake ||--o{ CaptureTrack : "ORM FK capture_take_id"
  CaptureTake ||--o{ CaptureSegment : "ORM FK capture_take_id"
  CaptureSegment o|--o{ CaptureSegment : "ORM FK parent_segment_id"
  CaptureTake ||..o| RecordingSessionJSON : "source type + source id"
  CameraJSON ||..o{ CaptureTrack : "camera_id string"
  VideoJSON o|..o{ CaptureTrack : "video_id string"
  CaptureTrack ||..o{ MediaFragment : "capture_track_id string"
  CaptureTrack ||..o{ TrackFinalization : "capture_track_id string"
  TrackFinalization ||..o{ TrackTimelineSpan : "finalization_id string"
  MediaFragment ||..o{ TrackTimelineSpan : "fragment_id string"
  CaptureTake ||..o{ AnalysisJob : "metadata.capture_take_id"
  VideoJSON ||..o{ AnalysisJob : "videoId / multiview.views"
  VideoJSON ||..o{ CalibrationJSON : "video_id"
  CaptureTake ||..o{ SyncAndSceneJSON : "session_dir + revision"
  CaptureTake ||..o{ RosterSnapshot : "capture_take_id string"
  AnalysisJob ||..o{ RosterSnapshot : "job_id string"
  AnalysisJob ||..o{ RallyContextSet : "job_id string"
  AnalysisJob ||..o| ResultJSON : "job path"
  AnalysisJob ||..o| ReportJSON : "job path"
  AnalysisJob ||..o{ ModuleJobArtifactRef : "job_id string"
  SourceSnapshot ||..o{ ModuleSourceRef : "source_id string"
  AnalysisJob ||..o{ ModuleSourceRef : "owner_type + owner_id"
  AnalysisPlan ||..o{ AnalysisJob : "planId in payload"
  AnalysisArtifact ||..o{ ModuleJobArtifactRef : "artifact_id string"
  AnalysisArtifact ||..o{ ArtifactEdge : "consumer/input IDs"
```

所有模块表都已存在，并非建议新建表；本地这些表为空只证明本机没有已登记modular运行，不能推导功能不存在。

## 5. 当前本机只读数据库实测

读取摘要/可重查字段：`database-readonly-summary.json`；数据库完整schema摘要：`database-readonly-schema.json`。

| 项目 | 实测 | 限制与意义 |
|---|---:|---|
| field_sessions | 5 | 不代表历史拍摄场次总量 |
| capture_takes | 211（155 recording / 56 sync_recording） | 状态134 canceled、26 completed、51 failed，可能混有历史测试/取消记录 |
| capture_tracks / segments | 134 / 727 | track、segment指向Take均无孤儿 |
| Take关联缺失FieldSession | 151 | 确有引用异常，不能自动补造场次或认定全部为正式素材 |
| Take无Track | 133，均canceled | 取消前失败/历史清理可能合理，需分类，不应一概视为媒体丢失 |
| Track.video_id为空 | 110 / 134 | 24条有值均可找到Video登记JSON；空值需按失败/取消/原始分片/未finalize分类 |
| Track timing_authority | source_pts 8；missing 126 | missing中22条sync_quality=good，明确说明同步质量不能证明源PTS已建立 |
| Video登记JSON | 229 | 161条原路径当前不可达，需区分旧Mac/Windows路径、离线盘、临时测试、真丢失；本数非去重素材总量 |
| analysis_jobs | 58 | 24 single_view / 34 multiview，全部legacy_v1；57 real / 1 limited |
| Job状态 | 34 succeeded / 15 canceled / 8 interrupted / 1 failed | 历史控制面状态不能等同结果完整、算法质量或负责人验收 |
| Job引用 | 43带take，均存在；58带video，4个video ID无登记JSON | 需要结合main evidence索引和外盘核验，不自动删除Job |
| analysis roster/context | 7 / 15 | job冻结上下文已有能力 |
| 模块来源/计划/节点/产物/缓存表 | 本地均0行 | 必须另做真实modular验收；不能只看表存在 |
| backend/data/pickleball.db | 无业务表 | 不把旧空文件视为另一套有效平台数据库 |

完整schema已声明部分FK，但统一连接策略 `sqlite_runtime.py:131` 仅设置busy_timeout/journal_mode/synchronous，没有统一启用`PRAGMA foreign_keys=ON`。这与孤儿现象相容，但不能仅凭源码推定每次历史连接的设置与形成原因。下一步应在数据库副本做 `foreign_key_check` 和约束启用的兼容性预检，再决定最小修复，禁止直接在真实库启用并迁移。

## 6. 预录与采集已复用的流程、缺口

### 当前流程

```mermaid
flowchart LR
  A[上传已有视频] --> V[VideoService.save_upload\nVideoJSON + 文件]
  C[Camera注册/探测/预览] --> R[单摄或双摄采集\nSession + Take + Track + Fragments]
  R --> F[Finalize / merge / PTS\nregister_recording]
  F --> V2[同一VideoMetadata登记机制]
  V --> J[POST analysis/jobs\nJobStore + control SQLite]
  V2 --> CFG[同步/标定/名册/区间配置]
  CFG --> J
  J --> W[Worker共用执行入口]
  W --> L[legacy单视角或多视角执行器]
  W --> M[modular冻结计划和节点执行器]
  L --> O[Result / Report / artifacts]
  M --> O2[Manifest + artifacts + lineage]
```

证据：上传 `video_service.py:55`；录制登记同一模型 `:115`；Finalize `capture_finalizer.py:278`；双摄回填Track.video_id `sync_recorder_service.py:1882`；Job共用入口 `mock_analysis.py:235`；执行器分发 `analysis_executor_dispatch.py:878`；modular共用JobStore `analysis_runtime/service.py:26`。

上传目前并不会自动生成FieldSession/Take/Track。`CaptureTake.SourceSessionType`仅`recording/sync_recording`（`models/capture_take.py:35`）；多视角预检又要求take和session_dir（`multiview_coordinator.py:205,220`）。因此**已有两段预录视频上传 ≠ 已获得可审计双摄Take**。应优先设计导入适配，复用现有Video/Take/Track/同步/标定与下游，不另建全新媒体系统。

### 建议目标契约（待评审，非DDL）

导入适配输出：`import_request_id`（幂等键）、已有`asset_id + sha256`、各位置`locator_id/path`、每次登记`video_id`、`field_session_id/take_id/track_id`、`slot + camera_id + analysis_role`、`timing_authority + sidecar_digest`、`sync_revision + source_fingerprint`、`calibration_id/revision`、标注来源。保留每个Track的使用关系，即便两路字节相同；重复内容只能提示检查或共享物理内容，不能静默合并机位。

在下一Change中评审`SourceSessionType`扩展`prerecorded_import`或兼容来源声明的最小方案；本轮不把预录素材伪装成现场录制session，不写入生产Take，不执行Schema修改。已有source-session唯一约束可承接幂等导入键；历史recording/sync_recording保留原义。若暂不扩展枚举，可先用只读映射清单组织已有Take，不对新导入冒造业务对象。

建议统一身份：稳定Take/Track/Job引用、Asset内容身份、同步/标定revision命名和来源指纹契约。保留身份差异：Video ID是登记别名；Asset ID是内容；SourceSnapshot包含使用语境；camera_id注册ID与slot独立；运动员账号与P1分析身份独立。

适配层可解决：路径location映射、旧Session JSON字段、Video alias、旧Job JSON到现有控制面、已有Take来源映射。确需评审的schema最小调整：预录来源类型、云边稳定业务标识（若采用）、未来人/账户关系；不要预先合并app/control两库或创建通用媒体大表。

### 已交叉核验的接口缺口

前端Agent发现：Library单摄入口携带sessionId，`NewAnalysisPage`完整分析分支仅发送常规metadata/videoId/calibration（前端证据由其稿件列出）。后端 `mock_analysis.py:280-363` 无按video反查take的回填；`job_orchestration.py:618,624`直接复制请求metadata/recording_session_id。`VideoMetadata`也不含session/take。因此该入口可能产生不属于原录制卡片的full分析Job。两端源码链条成立，**尚未做浏览器端到端复现**。建议首批小范围修复：完整分支传递并服务端校验来源归属；验收覆盖Library再分析后关联、跨Take伪造来源拒绝、旧上传兼容。

## 7. 引擎与状态机事实

### 执行角色

| 维度 | 实际角色 | 证据 |
|---|---|---|
| legacy_v1 | 当前默认引擎，已有整套Result/Report流水线 | `schemas/analysis.py:247`; `analysis_executor_dispatch.py:884` |
| modular_v1 | 显式选择，要求modularRequest；准备source/model，plan preview，冻结参数和来源，节点重试/缓存/血缘 | `schemas/analysis.py:253`; `analysis_runtime/service.py:26`; `artifact_store.py:21` |
| single_view/multiview | 分析输入与编排种类，不是引擎版本 | `schemas/analysis.py:34` |
| late_fusion_v1 | legacy多视角路径，内部source jobs后融合/合成，可按显式条件降级 | `job_orchestration.py:753`; `analysis_executor_dispatch.py:901` |
| joint_tracking_v2 | legacy多视角共享canonical时间轴直接联合跟踪；需要权威同步预检 | `job_orchestration.py:751`; `analysis_executor_dispatch.py:897`; `multiview_coordinator.py:259` |

代码里“Parent+两child”的通用注释不适用于所有联合执行分支；应以执行分发和预检为准。没有计划把modular结果伪装成legacy报告：modular `reportId=None/resultKind=modular`（`analysis_runtime/service.py:40,48`）。

### 真实Job状态

```mermaid
stateDiagram-v2
  [*] --> queued: 创建并持久化
  queued --> running: 原子claim + workerRunId/attempt
  queued --> canceled: 排队取消
  running --> running: heartbeat / 有界可重试阶段或节点
  running --> succeeded: 结果发布/终态提交
  running --> failed: 不可重试/次数耗尽
  running --> canceled: cancelRequestedAt + worker协作停止
  running --> interrupted: Worker失联/超时恢复
  failed --> queued: 仅modular显式resume冻结计划
  interrupted --> queued: 仅modular显式resume冻结计划
```

`status`为uploaded/queued/processing/failed/completed/canceled/interrupted；`canonicalStatus`为queued/running/succeeded/failed/canceled/interrupted（`schemas/analysis.py:28`）；UI display为第三个兼容维度，不能各自维护业务完成标准。

- 可执行判断：modular有匹配planHash；legacy单摄queued可claim；multiview late fusion需fusion_ready/fallback_ready；joint需joint_ready（`job_orchestration.py:739`）。
- claim与heartbeat用控制面事务/条件更新；workerRunId用于拒绝旧lease（`:756,826`；`analysis_control_plane.py:205`）。
- 排队取消即时终态，运行取消只写请求，由执行器协作检查（`:866`）；terminal取消不反转状态。
- legacy重试限定`video-read/report/visualization/multiview-ball-analysis`等可重试阶段，并受`job_max_retries`控制，保留retryHistory/失败摘要（`:111,1406,1466`）；这不等同任意失败任务自动恢复。
- interrupted保持最后进度；外部worker PID仍存活时不只凭心跳超时抢占（`:1065,1083`）。这是**本机进程存活**语义，不是跨场馆节点lease方案。
- modular resume仅接受failed/interrupted，读取原plan，不重取默认配置；取消任务不能同IDresume（`analysis_runtime/service.py:85`）。legacy没有同等通用resume API，重新提交/新版本与resume要分开。
- `/result`在interrupted时返回状态摘要，`/report`对interrupted返回409（`api/routes_analysis.py:332,355`）。部分产物可能可读，不等同完成报告。
- modular manifest的completeness为complete/partial/none，结合目标节点和产物可用性判断（`analysis_runtime/service.py:57`）；legacy `AnalysisArtifacts`有逐产物状态及降级标志（`schemas/pipeline.py:41`）。

### 采集/处理是独立维度

```mermaid
stateDiagram-v2
  state Take {
    [*] --> starting
    starting --> recording
    starting --> failed
    starting --> canceled
    recording --> completed
    recording --> partial
    recording --> failed
    recording --> canceled
  }
  state Merge {
    [*] --> pending
    pending --> running
    running --> completed_merge
    running --> failed_merge
  }
```

上图为已有状态词汇及录制完成聚合语义，具体transition由coordinator/completion/finalizer处理，不能声称所有Take创建均显式经过starting（`create_capture_take`当前直接recording）。FieldSession允许planned→live/completed→archived（`field_session_service.py:24`）。Fragment另有interrupted/discarded；Take completed与merge completed、两路可用、PTS齐备、同步确认、Job succeeded分别验收。

人工复核存在名册/同步确认、VIDAT导入审计、Segment非破坏式修正等具体机制；没有统一`reviewed/approved`任务终态的证据。报告导出应由前端已有导出路径具体核验，后端JSON report可读不能当作PDF/DOCX导出已验收。

## 8. main隔离测试与CI排除两组

### 本轮执行记录

从main快照backend为cwd，使用现有 `backend/.venv/bin/python`：Python3.11.15、pytest9.1.1、SQLAlchemy2.0.51。依赖来自本机既有环境，**未重建main锁定依赖环境**；因此这不是完整CI复现。

1. `python -m pytest -q -rs -p no:cacheprovider tests/test_analysis_worker_liveness.py tests/test_video_catalog_api.py tests/test_capture_storage.py tests/test_frame_timing_provider.py tests/test_hybrid_ball_regression_fixture.py tests/test_sync_recording.py`
   - **88 passed, 1 skipped in 1.90s**。
   - 跳过：hybrid真实60s产物路径不存在（测试给定固定路径，不能推导整个Elements未挂载；本轮Data Agent另核实实际盘）。
   - 日志：`main-backend-targeted-tests.log`。
2. `python -m pytest -q -rs -p no:cacheprovider tests/test_modular_analysis_runtime.py tests/test_analysis_runtime_reliability.py tests/test_multiview_orchestration.py tests/test_recording_lifecycle.py`
   - **105 passed, 2 warnings in 11.04s**。
   - warnings为httpx/Starlette TestClient和Pydantic Config弃用提示，不是功能失败。
   - 日志：`main-backend-runtime-tests.log`。

TestClient的确切覆盖仅 `tests/test_modular_analysis_runtime.py:329`：POST `/api/analysis/plans/preview`，POST `/api/analysis/jobs`（陈旧planHash冲突、正常modular提交、显式新版本、不可用target），GET `/api/analysis/jobs/{id}/manifest`。它使用测试runtime和monkeypatch，不调用浏览器，也不验证真实模型。Video catalog用例直接调用route函数和mock VideoService，不能写成HTTP上传集成已通过；lifecycle/sync组也不能写成真实RTSP集成已通过。

测试隔离：`tests/conftest.py:24`列举数据/数据库/上传/输出/录制/模型等隔离变量，`:42`在collection前指向临时根，`:109`修正Video单例，`:174`按需使用临时SQLite。未请求真实摄像机；测试中媒体写入仅tmp_path合成数据，未运行真实模型全片推理。生产库读取使用标准库只读连接，不通过会触发启动建表/补列的应用DB入口。main测试源码与依赖路径都记录在日志；首次本地分支同6组88/1结果另存 `backend-targeted-tests.log`，不与main193项重复计数。

### CI两组为何被排除

- 当前main `.github/workflows/quality.yml:64-66`仍整文件`--ignore test_hybrid_ball_regression_fixture.py / test_sync_recording.py`。main已固定Ubuntu24.04和增加`-rs`跳过说明，不能沿用本地旧`ubuntu-latest`风险作为main现状。
- 引入提交`e365e008695d97af90208d7dc0445e665b10ffae`说明：当时认为两文件硬编码`/Volumes/...`外接盘路径导致无盘CI失败，并沿用排除。这是**历史排除理由**，不是今天每个用例的实际需求。
- hybrid文件`:14`前三个测试读仓库固定fixture；只有`:55`真实60s产物测试需要外盘，当前`:57-58`已有存在性skip。整文件排除使可移植契约回归也不运行。
- sync文件`:34`为无摄像机单元测试，路径示例用于mock/staging分支，并非一律访问该路径；`:649`服务测试、`:886`模型测试；`:1099`Integration只验证FFmpeg可用，未提供真实RTSP设备端到端测试。本轮该文件在隔离main环境通过，不能把这认作真实双摄采集验收。

建议下一独立小Change：恢复可移植用例到普通CI，私有素材测试改显式标记+配置locator/manifest；使用固定合成双流片段验证同步时间语义；外盘真实产物验证进入受控本机或自托管验收作业，报告skip原因和运行资产指纹；真实设备验收单独记录Camera ID、固件/流配置、实际ffprobe、PTS/同步误差、断流与重连、存储离线恢复。不能为CI绿而复制或改写真实科研结论。

## 9. 最小验收输入（供PB-029整合）

| 门槛 | 源码/单元证据 | 后端/前后端集成 | 真实输入端到端 | 本轮结论 |
|---|---|---|---|---|
| 单Video登记/目录/读取 | VideoService及catalog测试 | 后端route测试已跑；浏览器未跑 | 真实双摄导入未做 | 部分代码验证 |
| 预录双摄→Session/Take/Track | 现场模型和preflight已存在 | 正式导入适配未实现/未联调 | 未跑 | V1缺口候选 |
| Camera注册/探测/预览 | API源码齐全 | 本轮未请求真实API | 无设备探测/预览 | 未实测 |
| 单/双摄采集与finalize | lifecycle/sync合成单元通过 | 部分后端状态测试通过 | 无真实双流录制 | 未现场验收 |
| 来源PTS/同步/标定 | timing/modular/multiview预检通过 | 同步UI未联调 | 固定真实产物路径缺失skip | 不可标真实通过 |
| Job提交/claim/取消/失联 | worker/liveness与orchestration通过 | TestClient模块计划/提交通过 | 无真实Worker推理运行 | 代码层有证据 |
| modular缓存/血缘/恢复/部分结果 | modular/reliability通过 | 本机真实module表为空 | 未跑模型 | 不能声称产品主流程已切换 |
| 名册/人物/时间关联 | snapshot与hash机制源码 | 本轮未完整人物链路联调 | 未跑真实身份稳定性验收 | 未验收 |
| 产物持久化/离线存储降级 | storage测试通过 | 部分路径适配测试通过 | 未拔盘重连/重启现场 | 部分代码验证 |
| 结果回放/可视化/导出 | 后端Result/Report API存在 | 由Frontend稿补充 | 未做浏览器真实全链 | 不据API存在宣告导出通过 |
| 模型与依赖 | 既有prepare/checksum/version机制 | 测试用合成/桩 | 未证明当前部署权重齐备 | 单列部署准备门槛 |
| 云边边界 | 目前本地Worker/PID、绝对路径、SQLite机制 | 无跨节点控制集成证据 | 无云边部署 | 目标契约待评审 |

云边建议只定义契约：cloud task_id与edge job_id映射、edge/venue identity、幂等命令、可用性与执行状态分开、产物逻辑locator+digest、模型/配置版本、断网本地访问与恢复对账。现有worker lease是本机语义，不能直接宣称已是云调度系统；本轮不决定队列、云服务、数据库或硬件规格。

## 10. 下一阶段建议（待负责人批准）

| 优先级/候选Change | 现有基础与具体问题 | 最小范围、前置依赖、风险、验收 |
|---|---|---|
| P0 预录双摄来源关联适配 | Video登记和Take/Track已在；上传不生成业务来源，multiview又要求Take | 依PB026/030批准导入契约；保留原文件与重复使用关系，增加显式来源语义/幂等与只读预检；风险为历史source枚举/路径兼容；验收重复导入不重复业务、相同内容不同slot保留、错误同步/标定阻止提交。值得独立Change。 |
| P0 修复已有入口归属断点 | 单摄full再分析可能丢Session/Take，后端不回填 | 前后端传递并验证现有来源字段；前置关系审计；低至中风险；验收Library关联、来源错配拒绝、普通upload兼容。可独立小Change。 |
| P0 只读引用巡检与修复预览 | 151孤儿场次引用、4个Job视频登记缺失、离线路径 | 复用main evidence索引/locations，输出可审核映射与修复计划；不自动创建场次/删Job；中风险；验收可区分离线/跨平台/真缺失/测试，运行无数据副作用。可独立Change。 |
| P1 生命周期验收和CI范围修复 | 193项本轮专项通过，但两组整文件忽略、真实门槛未跑 | 先分离portable与private/设备用例，固定资产指纹和验收window；前置PB029矩阵；低风险；恢复普通CI的便携测试且私有skip可见，独立设备作业不伪造通过。独立Change。 |
| P1 legacy/modular呈现契约补齐 | 共用控制面但不同Result/Manifest契约；本地modular无真实记录 | 按产品批准的目标提供一致生命周期/可用性展示，保留引擎显式选择；不整体迁移；中风险；失败/partial/恢复后状态一致，legacy报告兼容。可独立Change，需先明确V1纳入范围。 |
| P2 云边最小接口 | 现有本地外部Worker、逻辑产物引用可复用；PID/本地路径不是跨节点契约 | PB026-029后拟云边注册/命令/回执/版本/locator最小技术提案；风险为重复执行和断网对账；验收断网继续本地分析、重连幂等回执、模型版本可追溯。值得独立Change，具体基础设施待决。 |

不将上述建议登记为已批准开发任务；未创建任何OpenSpec Change。对应Notion主任务由主Agent统一同步：PB027（领域）、PB028（流程）、PB029（验收），PB030资产索引由Data Agent补充。


## 11. 对应 Notion 文档

- 领域对象/ER：<https://app.notion.com/p/414f602574aa817faa08f95cd730f87e>。
- 验收/测试基线：<https://app.notion.com/p/414f602574aa810fbbb7ef20ca054aaf>。
- 当前与目标流程：由主 Agent 统一同步至本轮流程文档，链接以交付总索引为准。
- 本稿仅提供证据，不独立改变Notion任务状态；与各正式交付的关系由总索引记录。
