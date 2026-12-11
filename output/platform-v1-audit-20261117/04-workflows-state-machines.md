# 平台当前与目标业务流程及状态机

待评审；尚未冻结或批准目标行为。任务 [PB-028](https://app.notion.com/p/41af602574aa8158b605f49f98277499)。Notion：[18｜Platform V1当前与目标业务流程及状态机](https://app.notion.com/p/41bf602574aa8154bc8bf19e9da6b003)；领域关系见[03](https://app.notion.com/p/414f602574aa817faa08f95cd730f87e)，云边见[17](https://app.notion.com/p/41af602574aa81d2aa5ddee38fcb358a)。依据：PB-026产品稿、PB-030索引、main@d1b74f0源码及本轮隔离测试。

## 当前路径与已有复用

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


## 目标双输入、同下游流程（建议）

```mermaid
flowchart TD
 A[已有真实双摄预录视频] --> A1[读已有登记与内容索引]
 A1 --> A2[导入预检与显式配对适配：待补]
 B[固定摄像机] --> B1[已有Camera注册 探测 预览]
 B1 --> B2[已有CaptureConsole单摄 双摄录制]
 B2 --> B3[Finalize Merge PTS与视频登记]
 A2 --> U[共同FieldSession Take Track Video使用关系]
 B3 --> U
 U --> P[共同可用性 时间源 同步 标定 名册检查]
 P --> S[明确窗口和输入配置快照]
 S --> J[已有AnalysisJob与控制库]
 J --> W[已有Worker与显式引擎分发]
 W --> AR[既有结果与产物持久化]
 AR --> R[同源回放 部分可用提示 人工复核]
 R --> E[批准格式的报告导出：待补]
 C[未来云端集中任务意图] -.待设计幂等派发.-> J
 J -.执行事实与产物索引回报.-> C
```

A2只补预录输入缺失的来源适配，不重建媒体服务；B1/B2/B3已有，实机稳定性仍未验收。同步以具体时间域和版本为准；当前参考ct_6949bef776a5的sync映射仅覆盖部分时域，不能据文件全长直接允许全段权威分析。

## 状态维度和失败处理契约

| 维度 | 当前事实 | 建议补齐的可见行为/验收 |
| --- | --- | --- |
| 文件可用性/处理 | 原片存在、merge、PTS、登记各独立 | “可播放”“已登记”“源PTS齐备”“可提交权威双摄”分别提示；一份成功不代表两路完成 |
| 任务创建排队 | JobStore/控制SQLite、可执行条件和claim已有 | 前端与后端持久化来源一致，不能只凭videoId推断Take |
| Worker执行 | lease/workerRunId/heartbeat，本机PID存活恢复判断 | 进程退出/心跳失联/旧lease回报单独测试；未来跨节点需新协议 |
| 取消与重试 | queued立即取消；running协作取消；legacy仅有界阶段重试；modular可resume | 新建重算Job与同ID恢复在UI/审计中分开；取消/完成竞争保留事实 |
| 失败/部分结果 | canonical failed/interrupted/canceled；modular complete/partial/none；legacy产物有状态 | 不因有文件就标成功；允许按能力显示可用产物及缺口；full报告保持真实门控 |
| 人工复核 | roster/同步确认、Segment修订和标注导入已有 | 通用报告review不是现有Job终态，拟追加复核记录，保留算法原值 |
| 报告导出 | report JSON可读；已有trace/同步下载，未见通用正式PDF/CSV闭环 | 负责人选择最小格式，加入来源/Job/版本，导出不默默取最新其他Job |
| 云边 | 当前为本地Worker | cloud intent与edge execution分开；幂等键、事件序、离线对账与取消回执为待审契约 |

## 模块依赖

```mermaid
flowchart LR
 Video[Video登记与Storage解析] --> Take[Take Track及时间证据]
 Capture[Camera Capture Finalizer] --> Take
 Take --> Sync[同步 标定 名册上下文]
 Sync --> Submit[Job创建与输入校验]
 Submit --> Control[控制SQLite Lease Heartbeat]
 Control --> Dispatch[Worker 执行器分发]
 Registry[Module Source Model Plan] --> Dispatch
 Dispatch --> Artifact[Result Report Artifact]
 Artifact --> Library[Library 历史 结果回放]
 Take --> Library
 Evidence[既有Research Evidence身份位置索引] -.辅助追溯.-> Take
 Evidence -.辅助追溯.-> Artifact
 Cloud[未来云控制适配] -.边界待设计.-> Control
```

其中 Research Evidence 不拥有业务任务状态；Notion只拥有研发任务状态；执行任务以既有控制面为事实来源，GitHub保存代码/测试和实际交付。角色分工不能产生三个互相矛盾的完成状态。

## 需先补的断点

1. NewAnalysisPage full再分析漏传recording_session_id/take归属，必须在现有字段与来源校验范围修复（源码确定，尚未浏览器复现）。
2. 双文件上传不自动形成可用Take：SourceSessionType当前仅recording/sync_recording；导入适配需显式设计，不伪造采集历史。
3. Library逐来源catch为空数组，使“读取失败”和“没有素材”混同；保留局部容错并显示来源状态。
4. 历史Job缺代码/config/sync签名时保持unknown，不以当前HEAD补齐；旧pass/fail矛盾按原样保留。

详见 `08-openspec-candidates.md` 和 `06-acceptance-matrix.md`。本轮未改动状态机实现、未创建或Apply Change。
