# 平台业务对象和数据关系图

待评审设计；未执行 DDL/迁移。Notion：[03｜核心数据契约与接口依赖](https://app.notion.com/p/414f602574aa817faa08f95cd730f87e)；任务 [PB-027](https://app.notion.com/p/41af602574aa81caa2e4f9f6ae4cf4ac)。范围依托 PB-026 产品稿、PB-030 真实资产索引和 PB-025/main@d1b74f0。素材引用与数量以 `02-assets-report.md` 及 `assets/` 索引为准；本机库快照混合历史与 fixture，不代表生产库存。

当前关系图先于目标图。实线/虚线表示源码声明 FK 与应用引用，实际约束是否启用须单独核验；不是把所有对象误写成 SQL 表。所有源码引用相对 backend/app，详见 `backend-evidence.md`。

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


## 目标领域关系（建议，非新表清单）

```mermaid
erDiagram
  ContentAsset ||--o{ AssetUsage : "同字节多次使用仍分别保留"
  ContentAsset ||--o{ AssetLocation : "原目录与备份位置"
  ContentAsset ||--o{ VideoRegistration : "兼容多个Video ID别名"
  AssetUsage ||--o| CaptureTrack : "本次机位使用映射"
  PhysicalCamera o|--o{ CameraRegistration : "物理身份与注册ID映射"
  CameraRegistration o|--o{ CaptureTrack : "设备来源"
  FieldSession ||--o{ CaptureTake : "沿用既有场次"
  CaptureTake ||--o{ CaptureTrack : "slot与role按Take生效"
  CaptureTake ||--o{ CaptureSegment : "业务时间区间"
  CaptureTrack ||--o{ TimingEvidence : "源PTS与sidecar版本"
  CaptureTake ||--o{ SyncRevision : "参考机位与映射有效域"
  CaptureTrack ||--o{ CalibrationRevision : "机位与场景有效期"
  CaptureTake ||--o{ RosterContext : "分析人物与确认时段"
  AnalysisJob ||--|| InputSnapshot : "冻结本次使用而非只指最新配置"
  InputSnapshot }o--o{ AssetUsage : "来源摘要与角色"
  InputSnapshot }o--o{ SyncRevision : "确认revision"
  InputSnapshot }o--o{ CalibrationRevision : "确认revision"
  InputSnapshot }o--o{ RosterContext : "身份时间有效域"
  AnalysisJob ||--o{ AnalysisArtifact : "产物类型版本可用性"
  AnalysisArtifact ||--o{ ResultOrReport : "结果与报告视图"
  ResultOrReport ||--o{ ReviewRecord : "人工意见追加不改旧产物"
```

ContentAsset/AssetUsage/AssetLocation直接复用 main `research_evidence` 的 `a_` 内容身份、`usages` 与 `locations.local.json` 概念；先作为索引/适配契约，不创建平行媒体库。完整 SHA 是比对依据，短 ID 冲突必须拒绝。VideoRegistration 是对已有 Video JSON 的领域称呼；ResultOrReport、ReviewRecord 是目标语义，不宣称已有通用 SQL 表。PhysicalCamera稳定身份和通用复核记录尚待设计。

## 三类身份及关系必须分开

- 文件内容由 SHA/Asset ID 标识；路径仅是位置，Video ID 是登记别名。重复路径/重复内容可去重存储建议，不能删除原登记与使用关系。
- FieldSession/Take/Track、slot、camera_id和analysis_role表达一次采集使用。Data Agent核实7月19与7月20的174/175角色会交换；禁止把174全局硬编码为cam1。两个PTS sidecar内容相同，也仍保留两路上下文。
- Player_N、P槽位、局部track及global分析身份、名册人、真实账户不是同一个对象。当前账户/跨场运动员主体系未实现；身份映射应带时间域、确认依据，指标资格与身份确认分开。

## 存储职责与兼容、调整清单

| 问题 | 优先处理方式 | 是否需要Schema | 历史兼容和迁移风险 |
| --- | --- | --- | --- |
| 原片、备份、不同OS路径失效 | 现有locations与只读映射，保留原路径和可达状态 | 否，先索引 | 路径不是资产身份；离线/跨机器与真正缺失要分开 |
| 同一路径多个Video ID | 显式alias与多登记使用映射，不批量合并ID | 优先适配；索引足够 | Job、calibration、Track和旧JSON仍引用旧ID |
| 预录双摄来源类型 | 沿用Video/Take/Track，评审最小导入来源枚举与幂等键 | 可能仅枚举/契约变化，未批准 | 不能把预录伪装成现场recording；保留source_session唯一约束 |
| Take孤儿场次/Track无video | 分类取消/失败/未finalize/fixture/缺失；在副本预检 | 本轮否 | 直接加FK/NOT NULL可能破坏历史记录，禁止生产批修 |
| 已有app与control SQLite | app负责场次采集；control负责Job租约与执行；modular继续既有表 | 无证据要求合库 | 建库启动可能补列，审计只用只读SQLite |
| PTS/同步/标定版本 | 使用sidecar摘要与revision + 有效时间域；冻结输入引用 | 先兼容JSON/SourceSnapshot | nominal FPS不等于源PTS；不可给旧Job补造当前revision |
| Result/Report与部分产物 | 沿用文件与artifact manifest，统一可用性适配 | 优先API/展示契约 | 不把失败或partial改成成功，不覆盖旧产物 |
| 云边逻辑身份与人/权限 | 小范围独立契约，选定部署阶段后再设计持久化 | 可能；此轮不建表 | 不把local camera ID、PID或路径直接当全球ID |

本轮没有提出合并全部数据库或一次新增大量表。后续确需DDL时，应先在副本输出外键/引用检查、影响行数、备份与回滚、旧API fixture兼容，再提请审批。

### 建议目标契约（待评审，非DDL）

导入适配输出：`import_request_id`（幂等键）、已有`asset_id + sha256`、各位置`locator_id/path`、每次登记`video_id`、`field_session_id/take_id/track_id`、`slot + camera_id + analysis_role`、`timing_authority + sidecar_digest`、`sync_revision + source_fingerprint`、`calibration_id/revision`、标注来源。保留每个Track的使用关系，即便两路字节相同；重复内容只能提示检查或共享物理内容，不能静默合并机位。

在下一Change中评审`SourceSessionType`扩展`prerecorded_import`或兼容来源声明的最小方案；本轮不把预录素材伪装成现场录制session，不写入生产Take，不执行Schema修改。已有source-session唯一约束可承接幂等导入键；历史recording/sync_recording保留原义。若暂不扩展枚举，可先用只读映射清单组织已有Take，不对新导入冒造业务对象。

建议统一身份：稳定Take/Track/Job引用、Asset内容身份、同步/标定revision命名和来源指纹契约。保留身份差异：Video ID是登记别名；Asset ID是内容；SourceSnapshot包含使用语境；camera_id注册ID与slot独立；运动员账号与P1分析身份独立。

适配层可解决：路径location映射、旧Session JSON字段、Video alias、旧Job JSON到现有控制面、已有Take来源映射。确需评审的schema最小调整：预录来源类型、云边稳定业务标识（若采用）、未来人/账户关系；不要预先合并app/control两库或创建通用媒体大表。

