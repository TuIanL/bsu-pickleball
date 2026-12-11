# 瞬境双摄视频资产与使用关系审计报告（PB-030，待评审）

对应 Notion： [16｜双摄素材与既有采集能力](https://app.notion.com/p/41af602574aa81b397d5f9623c38d6e1)；[PB-030](https://app.notion.com/p/41af602574aa81a29a09f08eb7db40ef)。

审计日期：2026-11-17（用户时区 America/Los_Angeles）。这是本轮只读实物核验与治理建议，未实施迁移、去重、重编码、DDL或业务代码变更，未运行模型。报告提交评审不代表负责人已验收。

代码基线：PB-025与GitHub main为 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`；当前本地checkout为 `f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb`。本文引用的video_service.py与schemas/video.py经 `git diff d1b74f0 HEAD -- <两文件>`确认无差异；main新增的research_evidence资料用 `git show d1b74f0:<path>`读取。素材与本地数据库为本次读取快照，不反推它们的历史运行代码版本。

## 1. 结论与证据口径

已经存在可访问的双摄采集、登记、同步、标定、标注与分析产物体系。当前应以这套体系补齐引用和可追溯性，不应重新建一套媒体服务取代它。真实比赛/训练素材的存在由负责人确认，且本次在外接盘找到了摄像机174/175的采集文件及对应会话元数据；每个目录对应的是录制Take，不能直接换算成比赛场数。

在明确的项目相关根中发现930个媒体路径，解析后905个不同目标路径（904个可读目标，另有1个缺失目标被两个VIDAT符号链接引用）；其中含原始TS、合并MP4、派生覆盖视频、重复位置、夹具和未知来源。这个数字不是正式素材数。扫描根、每个位置和错误保存于 `assets/file-discovery.json`；视频容器实际探测结果在 `assets/all-video-inventory.csv` 和同名JSON。所有路径只属于本机审计映射，不应被当作可公开的research_evidence分享包。

本轮对采集主目录38个merged MP4和备份目录12个merged MP4进行当前全文件SHA256，共50个文件位置。剩余原始TS、派生视频、未知来源和动作数据集没有冒充为已重算摘要：对应字段明确为空/not_checked。摘要核验覆盖和读取前后size/mtime结果以 `assets/final-summary.json` 为准。

文件分类保持依据：负责人确认已有实拍；Camera ID、View Slot、Take等由会话/manifest/数据库恢复；只有既有证据包明确声明的核心双摄沿用operator_declared real。其余采集根文件暂标camera_recording_candidate，依据是存储来源与业务映射，不表示已逐片确认画面内容。合法容器、1080p或文件名都不会使unknown自动变成real。`tests`路径或明确smoke/test文件名仅提供夹具分类证据，未分类的微型视频不擅自归入正式素材。

## 2. 发现到的现有位置

| 当前可访问位置 | 媒体路径数 | 含义与边界 |
|---|---:|---|
| 项目 `data` | 464 | 历史/测试混合登记；196个媒体文件≤32B；不是464个比赛视频 |
| 项目 `backend/data` | 100 | 当前可读媒体位置，另有大量历史JSON登记指向失效路径 |
| 外盘 `视频录制` | 141 | 包括68个TS、38个merged MP4、31个analysis输出MP4和4个其他MP4 |
| 外盘 `视频录制备份` | 32 | 备份位置，必须逐内容验证，名称不代表同字节副本 |
| 外盘 `外拍素材` | 50 | 手机/网络摄像头/其他外拍，场景与双摄配对未逐一人工确认 |
| 外盘 `vidat标注` | 1 | 目标take的标注工作包视频 |
| 外盘 `数据集/原视频` | 1 | 数据集源视频，不能自动视为现场固定双摄 |
| 外盘 `分析任务` | 41 | 旧分析归档，含结果覆盖视频 |
| 外盘旧Mac `backend/data` | 100 | 历史副本，12个符号链接已保留解析结果，不与当前登记库混为同一实例 |

外盘根为 `/Volumes/Elements/项目/匹克球/`，旧Mac副本为 `/Volumes/Elements/TG的MacBook Air/backend/data`。项目 `datasets`、`storage` 在本次媒体后缀枚举中无匹配视频；`public`目录不存在，已记录为扫描错误，不误报权限受阻。没有对整块盘的私人目录进行无差别枚举。

补充恢复了两套动作数据集的现有 `annotations/actions.v3.json`、origin registry/review、dedup报告，以及WRSSC缓存报告和VIDAT标注。`/Volumes/Elements/项目/dataset/videos`实际枚举到1084媒体文件；现有actions.v3登记1084 clips、12 skipped，WRSSC缓存报告有947记录。这些属于历史数据集/标注体系，不等同于1084场或947场现场比赛，也不代表本次已复核其标签。`assets/existing-dataset-clips.csv`保留既有1084条来源/片段引用与历史video_meta，明确标not_checked；`assets/existing-dataset-index.json`保留所读索引位置和结构摘要。动作数据集的第二副本未完成全量逐文件元数据复核；未解包ZIP/RAR、未重新统计所有派生帧或张量缓存。

`docs/外接硬盘资料迁移_2026-10-26.md:1`记录的是Windows D盘迁移历史及当时核验数字，当前Mac没有据此宣布D盘可访问，也没有将历史168,907文件等数字当作本轮盘点值。

## 3. 现有登记和业务关系

上传通过 `VideoService.save_upload` 生成 `video-*` ID，在uploads写媒体和同ID JSON（本地源码 `backend/app/services/video_service.py:55`）。录制通过同一VideoService的 `register_recording` 写uploads JSON，原视频保留在录制目录，ID为 `rec-*`，恢复时可传入原ID（同文件:115）。两者已经共享VideoMetadata与后续按Video ID读取的入口，不应宣称需要从零新建媒体系统。

VideoMetadata当前有id、原文件名、大小、path、时间与source，没有内容SHA256字段（`backend/app/schemas/video.py:16`）。因此Video ID是业务登记身份，不能当作文件内容身份；同字节再次上传会有另一个Video ID，历史录制重复登记也可能有多个ID。

本轮只读SQLite使用 `mode=ro`、`PRAGMA query_only=1`和读取事务，未调用应用lifespan、未跑自动schema初始化、未使用immutable忽略WAL。每个文件单独读取，不声称两个数据库之间有跨库原子快照。

| 实例 | FieldSession | CaptureTake | CaptureTrack | AnalysisJob |
|---|---:|---:|---:|---:|
| `data` | 325 | 427 | 154 | 236 |
| `backend/data` | 5 | 211 | 134 | 58 |

这些是带夹具的本地实例记录数，不代表正式业务量，也不能相加当作唯一资产量。完整takes/tracks/jobs与实例路径在 `capture-takes.json`、`capture-tracks.csv`、`analysis-usage.csv`。其中AnalysisJob来自各自analysis_control.sqlite3，其他核心采集对象来自各自app.sqlite3。

```mermaid
flowchart LR
  F[FieldSession] --> T[CaptureTake]
  T --> K[CaptureTrack: camera + slot + video_id]
  C[Camera:物理设备登记] -. camera_id .-> K
  V[VideoMetadata:业务登记ID] --> P[实际文件位置]
  K -. video_id跨存储引用 .-> V
  T --> M[manifest / recording_session JSON]
  T --> S[sync calibration + PTS sidecars]
  T --> B[场地scene / canonical frame / basic calibration]
  J[AnalysisJob] -. videoId / joint view inputs .-> V
  J -. capture_take_id上下文 .-> T
  J --> A[analysis目录 / output结果与诊断]
  N[VIDAT package / 人工segments] --> T
```

箭头描述当前持久化引用，不表示全部跨库外键已存在。`job-relationship-edges.csv`区分job.video_id精确输入、take上下文、parent/previous/source Jobs；primary索引中的analysis_job_ids为“通过Take或Video关联到的Jobs”，不声称它们全部直接消费了该文件。

## 4. 一个可复核的完整样本

目标take目录：`视频录制/captures/2026-07-20/take_sync_20260720_122645_317228`。

| 对象 | 当前证据 |
|---|---|
| FieldSession / Take / recording session | `fs_1e15fa577df5` / `ct_6949bef776a5` / `sync_20260720_122645_317228` |
| cam_1 | Camera 174，Video `rec-126e7bdd17`，Track `tr_5978d5b8cfd2` |
| cam_2 | Camera 175，Video `rec-e5105932b0`；其余Track详情见CSV |
| 174内容 | `a_f16e5a2f015c`；SHA256 `f16e5a2f015ca9144122572bcd2f4c18772edcb757237a6bee4f4b36c1c655cc`；1,237,383,185 B |
| 175内容 | `a_bc957337e964`；SHA256 `bc957337e964a78c3eac08b1d8326351fef7742db0c5041de7f78767bee698ef`；1,237,170,373 B |
| 实际容器元数据 | 两路H.264、1920×1080、avg/r frame rate=60/1、698.8s、time_base=1/15360、start_pts=0；仅读容器，未全片解码 |
| PTS | 两个sidecar均41928行、0至698.783333秒，同SHA `15c5d2b304d31d4fd4c4bc15f1611ee269d169a7f6c93a39fd73a4d66b3bd2b1`；不同机位使用关系各自保留 |
| 同步 | rev0、manual_anchors=3、175 offset=36.1960219ms、rate=.9999709623、RMS=4.163578ms；有效范围3.4–565.116667s，coverage=.80384955 |
| 场景标定 | `metadata/metric-court-scene/current.json` rev21、status=ready；这是当前文件状态，不代表所有历史Job使用rev21 |
| 人工标注 | 当前backend库有该Take的5个VIDAT包引用，外盘另有vap_799db0c04555工作包；版本/逻辑删除等见annotation-packages.json |
| 历史使用 | 关联Jobs见analysis-usage.csv；包括 `job-43e7475fd8`、`job-7ab0b2ea60` 等，按精确输入或Take关系分别解释 |

本轮重算的主视频SHA与GitHub main上 `research/evidence/baselines/bd136d6/manifest.json` 对应核心资产一致。该既有包为partial，Windows `job-0d8ec77a76`资产缺失；历史job-43e7475fd8有fail结论、7ab0b2ea60只在7–13s观测范围pass。本文保留这些原结论，不将索引稳定或容器60fps替换为整段算法通过。

另一份7月19日会话 `sync_20260719_091836_c13242` 将cam_1指定为175、cam_2指定为174，与上述7月20日Take相反。View Slot是使用关系，Camera ID是设备身份；必须读取每次Take的槽位映射，不能全局硬编码174=cam1。

同步sidecar两路同SHA表示相同时间数字序列，不表示两路画面是同一内容或已经同步；本轮未逐包重建源PTS或重新标注锚点，保留source_pts为历史sidecar/Track声明，并明确核验范围。

## 5. 异常、完整性和风险

1. 同一backend登记根有22组“同路径多个Video ID”。示例：7月15日174_s1.ts对应5个rec IDs；核心174_merged.mp4也有rec-126e7bdd17和rec-938a4f348a。它们应保留别名与使用记录，先检查引用再决定未来规范登记ID，不合并/删除既有记录。
2. 两套本地uploads共693条登记；backend/data的229条中161条当前路径不存在，data的464条均可找到路径，但后者含大量夹具。“路径存在”并非“合法媒体”。未发现本轮这两库间同一个Video ID映射不同path的冲突，不能外推为全历史无冲突。
3. 294条Jobs存在94条引用异常记录（Video登记缺失或Take在同实例缺失），含明确fixture对象。先标注真实/夹具/未知，再安排真实链路修复；不要把94解释为94个生产失败任务。
4. 外盘主采集35目录有19目录存在merged双视频、7目录存在正式sync_calibration.json、4目录存在metric scene current且文件status=ready。未在该位置找到不等于全系统完全不存在基础calibration。7个同步摘要coverage约.52–.80，不能以quality=good宣称整场范围通过。
5. 两个7月19旧会话仍保存status=recording（ct_1d1438ba035a、ct_80190ea68808），且未登记Video IDs。这是陈旧持久化状态线索，不说明当前设备正在录制；后续应只读复核进程/租约/fragment证据，再在获准的修复任务中处理。
6. 核心Take备份两视频各比主文件多1 B，当前全文件SHA不同。目录名“备份”与basename不足以证明内容等价。完整12项merged配对结果中10项同SHA、2项不同SHA，见backup-comparison.csv。字节不同本身不能确定原因、完整性或孰优孰劣，本轮没有篡改/损坏归因。
7. 主采集的analysis子目录把结果放在Take旁，归档outputs又以目录/符号链接访问；这是已有按Take追溯规则，不是必须搬走的错误。问题在于枚举时必须标source/fragment/merged/output，否则会把覆盖视频当作正式输入。
8. 容器探测初次结果中有196项容器错误、55项15秒超时及8项其他/未检，成功671项。196项主要落于极小夹具，超时项保持not_checked，不能据此宣布原视频损坏。最终与主视频第二次探测合并后的覆盖以final-summary.json为准；成功项也只是容器元数据，未进行全解码或画面语义核验。

详细异常原始行在reference-anomalies.json，适合上传评审的25行加备份摘要在anomalies-summary.csv。源码中新的恢复逻辑已允许复用原Video ID，历史重复登记仍需兼容，不能把“存在修复代码”写成历史数据已清理。

## 6. 应保留和应补齐的规则

保留：现有Video ID业务登记、Camera物理ID、Take/Track/Slot使用关系、按Take保存原始TS/merged/metadata/timeline/analysis的布局、独立analysis_control与app数据库、VIDAT版本与导入审计、标定/同步revision、legacy结果和历史判定、研究证据包的资产/使用关系分层。

优先复用GitHub main中 `docs/research-evidence-cli.md`、`docs/research-evidence-contract.md`、`backend/app/research_evidence` 的三层身份：内容asset_id=a_+SHA前12位，逻辑locator=asset://root/relative，本机位置留locations.local.json。同字节多个位置/机位保持多条usages；摘要前缀冲突必须拒绝。现有CLI是显式文件清单构建、不扫描磁盘、只读前后stat、输出新目录的证据登记工具。此次发现清单是它之前的审计补充，CSV不是新的平台媒体契约，也没有改写既有科研包。

建议分小步补齐（均是待批准研发建议）：

- 在既有登记入口增加只读探测/内容索引适配，Video ID仍保留；同内容关联asset_id及多个usages，不把机位/人员/时间基准放到内容去重代表值上。
- 给导入预录双视频提供对既有FieldSession/Take/Track的显式关联操作；摄像机录制继续使用既有桥接，不另起一套下游Job服务。
- 引用核验接口报告missing/unreachable/not_checked/mismatch，区分盘离线、路径陈旧、容器错误、摘要改变；无法重定位时保留历史记录。
- Job提交冻结视频内容/slot/PTS、同步revision/有效区间、标定revision、roster hash和配置/模型版本；复用现有快照字段与module artifact机制，不追溯回填未知历史运行版本。
- 给结果/索引枚举明确输入、merged、fragment、overlay、report和测试用途；对超过同步有效范围的窗口给出明确状态，门槛待产品/架构评审决定。
- 第一批修复以负责人选定真实双摄Take建立白名单，先复核它的输入、两路角色、标定、Jobs和回放闭环，再扩展历史存量，不先做全盘迁移。

## 7. 本轮交付与复核方式

主审计索引：all-video-inventory.csv/JSON（930媒体位置，含完整探测状态）、primary-video-assets.csv/JSON（50个merged文件的当前摘要与业务关联）、asset-usages.csv（内容与每次位置/机位使用）、context-assets.json（同步/标定/名册/PTS当前摘要）、backup-comparison.csv（主备实际内容对照）。

关系与治理索引：registrations.csv/JSON、capture-directory-index.json、capture-takes.json、capture-tracks.csv、analysis-usage.csv/JSON、job-relationship-edges.csv、calibration-index.json、annotation-packages.json、reference-anomalies.json、anomalies-summary.csv、existing-dataset-index.json、existing-dataset-clips.csv。

审计复现脚本只写本审计新目录：audit_assets.py（登记与50个merged内容核验）、enrich_inventory.py（容器元数据，15秒/文件）、finalize_audit.py（聚合与读取后stat复核）。它们没有修改源文件、真实DB、现有research_evidence包或业务代码。复查现有结果优先直接读CSV/JSON；不必无目的重算全部大视频摘要。

### 最终覆盖快照

| 核验项目 | 本轮最终结果 |
|---|---|
| 媒体位置 / 解析目标 | 930个位置；905个目标路径，其中904个可读目标、1个缺失目标由2个断VIDAT符号链接引用 |
| 逐位置容器探测 | 成功688；无可用视频流或容器错误202（其中初次196项为明确容器错误）；15秒超时未核实38；断链接未检2 |
| 50个merged文件当前全文件SHA | 50/50重算，40种唯一内容；50/50读取前后size/mtime一致 |
| 50个merged容器规格 | 37/50成功探测：均H.264、1920×1080、60/1；13/50超时，规格未核实，不能套用60fps |
| 主/备merged逐对比对 | 12项；10项SHA相同、保留各自位置/usages；核心Take两项SHA不同、各多1B |
| 同步/标定/会话/PTS等context文件 | 119个位置当前重算SHA；119/119读取前后size/mtime一致 |
| 全930位置读取前后stat | 928个可stat位置size/mtime一致；2个断链接无法核对，不宣称930全部稳定 |
| 未重算摘要范围 | 其他原始TS、派生覆盖视频、未选外拍、夹具及历史动作数据集；均保留not_checked/null |
| 既有数据集登记补充 | 1084条clip使用现有annotations恢复；该补充没有重新probe/hash，不算本轮已核验媒体 |

最终数字取自assets/final-summary.json。初次906个去重键后来发现将两条断链接分别用原位置计数；最终解析确认它们指向同一个缺失目标，修正为905。初次671/196/55/8的探测读数仅用于追踪第一次尝试，最终已合并第二次主视频探测成功的证据。

需要负责人决定：首批正式验收Take及使用窗口；所有历史candidate视频的real/fixture/unknown分类确认；备份差异的处理优先级；是否批准新增内容索引适配与导入关联变更；同步有效区间之外V1是阻止提交还是降级单视角。以上均未自动批准。
