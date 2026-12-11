# Explore：preserve-recording-analysis-lineage

2026-11-18（北京时间） · 瞬境 Platform V1 · P0-01 · 提交负责人评审

## 1. 执行摘要

最新 `main` 仍有单摄录制来源丢失。Library 已把 `videoId` 和 `sessionId` 传入创建页，Full 的标定完成回调只提交视频与分析配置。任务可以正常执行并按 `return` 返回原页，但刷新 Library 后，缺少 Session／Take 的 Job 不属于该录制。隔离 API 实验又发现，Legacy 只补顶层 Session 会复用无归属的旧 Job。Modular 已验证 Session 和视频，却仍可能按同一计算计划复用无归属的旧 Job，新版本也可能连到该旧 Job。推荐复用现有字段，在后端校验与补齐来源，并要求任务复用与版本链匹配同一来源。保留现有计划哈希、节点缓存和存储结构。

## 2. 代码基线与授权

- GitHub API 读回远端 `main` 完整 SHA 为 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`，与 PB-025 相同。直接核查该提交，隔离测试源码由 `git archive` 提取。[GitHub main 固定提交](https://github.com/TuIanL/bsu-pickleball/commit/d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08)
- 本地处于 `demo/ai-race-education-coach`，HEAD 为 `f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb`。开始时已跟踪文件无改动，存在上轮审计和其他交付共四个未跟踪输出目录。对 `main` 有五个独有教学助教提交（`0656b17` 至 `f6a1d53`）。核心创建、归属、JobStore 和 Modular 代码与 `main` 对照无本地独有改动。隔离检查期间原分支及已有输出保持原位。
- 核查了 `openspec list --json`、`main` 上的能力规范和归档、创建链的提交记录及 GitHub 开放 PR（查询为空）。`1ea968f` 实现模块来源绑定，`ccc2f9a` 加入专项创建，`8fd42dd` 让专项任务进入素材历史并直达进度。它们覆盖部分相关能力，现有 Full 回调和两条复用路径仍保留本报告所列缺口。未找到覆盖本问题的现行 Change 或已合并修复。
- 已读 Notion DEC-006～012 与总控、领域、流程及验收页。DEC-009 确认分析操作员、D/F 双门槛、开发双摄和单摄兼容回归，正式 F 保持完整综合分析与 PDF。DEC-010 明确预录双摄复用 Take／Track，DEC-011 确认边缘留原片、内部角色和场馆隔离。DEC-012 授权本轮 Explore；本报告提交评审后由负责人决定是否推进 Propose。由同一执行者分别完成架构、前端、后端和 QA 核查。[DEC-012](https://app.notion.com/p/41bf602574aa81ccaf75e4c28b8c8ca8)

## 3. 证据索引

以下为固定 SHA 下的仓库路径及行段。实际重复创建与持久化证据见第 5 节。

| ID | 位置与符号 | 可直接复核的行为 |
| --- | --- | --- |
| S01 | `src/services/libraryAnalysisRouting.ts:36–44,48–92` · `libraryAnalysisEntryPoints` | 单摄入口带 `videoId/source=recording/sessionId` 和 `return`。上传用 `/upload?videoId`。双摄联合与 A/B 机位走各自入口。 |
| S02 | `src/pages/NewAnalysisPage.tsx:39–44,73–82,114–181,438–446` · `ensureUploadedVideo`、`handleCalibrationComplete` | Full 读取已有视频，创建 payload 省略 Session 与 Take。Modular 将查询 Session 写入 metadata。两者分别组装导航。 |
| S03 | `src/services/analysisClient.ts:194–224,729–755,764–785,990–1005` · `normalizeAnalysisJobSummary`、`createAnalysisJob` | Full 把 `request.recordingSessionId` 序列化为顶层 snake case，metadata 原样传送。读取兼容顶层 snake case 和 metadata camel case。 |
| S04 | `backend/app/schemas/analysis.py:171–173,247–276,339–366` · `AnalysisUploadMetadata`、`AnalysisJobCreate`、`AnalysisJobSummary` | 可选双入口字段。Take 在 metadata。Summary 使用顶层 camel case，另保存 metadata。 |
| S05 | `backend/app/api/routes_analysis.py:98–106,211–262,285–360` · POST、GET、取消与结果端点 | POST 路由调用创建服务。Session 过滤匹配两个 Session 字段，未用 Take 反查。结果或报告以 Job ID 访问。 |
| S06 | `backend/app/services/mock_analysis.py:235–363,458–476`、`backend/app/services/job_orchestration.py:292–334,428–514,517–563,580–735` | Legacy 单视角查询视频存在后计算签名与复用，未验 Session／Take 归属。签名含完整 metadata，顶层 Session 未单独进入签名；JobStore 原样持久化两层来源，状态归一化不补来源。 |
| S07 | `src/hooks/useModularAnalysisCreation.ts:71–103`、`src/services/analysisModuleClient.ts:15–32`、`backend/app/api/routes_analysis_modules.py:56–76` | 单视频准备获取快照，提交带 metadata 与预览计划哈希。现有双摄另有 Take 准备端点。 |
| S08 | `backend/app/analysis_runtime/web_sources.py:22–72,75–111`、`backend/app/services/sync_anchor_service.py:122–163` · `verified_metadata` | 单摄仅声明 Session 时核对该 Session 的 `video_id`，不会补 Take。带 Take 的通用分支取双摄式 `registered_video_ids`，不能直接将其当作普通单摄 Take 的验证方法。 |
| S09 | `backend/app/analysis_runtime/sources.py:41–92`、`contracts/__init__.py:110–126,147–168,198–213`、`planner.py:16–47,132–135,226–240`（后两文件均在同目录） | SourceSnapshot 含 Video ID、媒体／时间摘要、机位；单视频默认位可为 `cam_1`。双摄 SourceBinding 校验输入，AnalysisPlan 不保存独立 SourceBinding 字段。 |
| S10 | `backend/app/analysis_runtime/service.py:26–54,57–82`、`backend/app/analysis_runtime/artifact_store.py:114–135` · `submit` | 沿计划哈希复用 queued/running/succeeded，新版本关联同哈希最近 Job。没有按录制来源筛选，SQLite 事务还写入计划和来源引用。 |
| S11 | `backend/app/camera/session_service.py:81–84,306–347,426–476,643–648,793–862,895–931,986–1002`；`backend/app/models/capture_take.py:38–66`；`backend/app/services/capture_take_service.py:127–135,285–309` | Session 生成与持久化，旧录制可缺 Take，现代单摄走 Take／Track，`source_session_type + source_session_id` 约束和查找已存在。录制停止的旧内部自动分析当前只传 Take／session_dir。 |
| S12 | `backend/app/services/video_service.py:55–84,115–150`；`backend/app/camera/capture_finalizer.py:125–152,275–297` | 上传与录制共享 Video 登记，录制可复用原 Video ID。最终合成有轨道和视频索引。 |
| S13 | `src/services/libraryAdapter.ts:260–314,325–343,405–453,553–599`；`src/components/library/LibraryItemWorkspace.tsx:120–149,399–401,482–525` | 单摄匹配 Session 或 Take，按 Job 状态展示进度、历史和结果。上传用 Video ID 且排除已知录制归属。分别请求的来源异常被 `safeList` 降为 []。 |
| S14 | `src/pages/AnalysisJobPage.tsx:125–182,199–215,807–842`；`src/pages/ReportPage.tsx:36–50`；`src/pages/VisionPage.tsx:139–143` | 轮询／结果读取以 Job ID 为主。回 Library CTA 与重开入口还使用导航上下文。 |
| S15 | `backend/app/services/storage_service.py:97–127,181–219,225–251`；`backend/app/services/analysis_executor_dispatch.py:146–156`；`backend/app/services/analysis_rally_context_service.py:1936–1969` | 新增 Take 会影响新 Job 的产物定位，并可能激活已有名册／回合上下文，需测试相容性。 |
| S16 | `src/pages/AnalysisTasksPage.tsx:455–460,1005–1018,1067,1298–1310`；`src/services/dualCameraAnalysisGrouping.ts:50–79`；`backend/app/services/mock_analysis.py:684–693,778–790,814–847` | 工程控制台当前只从上传分组剥离双摄派生 Job。缺归属还可令旧任务落入上传清理分支。引用有效性需独立验证。 |
| S17 | `backend/app/main.py:145–155`；`backend/app/core/api_auth.py:29–52` | 当前 API 有实例级 Bearer Token 门槛，当前身份体系无法表达 DEC-011 的多场馆授权。 |

## 4. 当前三条调用链

```mermaid
flowchart TD
  Rec["Library 单摄录制 Session + Video"] --> New["NewAnalysisPage 路由已有 Session"]
  New --> Full["Full 标定完成，提交 Video 和分析配置"]
  New --> Mod["Modular 准备 Video 快照，再提交 metadata.Session"]
  Up["普通上传或已有 upload Video"] --> Upload["ensureUploadedVideo 新登记或复用 ID"]
  Upload --> Full
  Upload --> UploadMod["Modular 单视频准备，无录制声明"]
  Full --> Legacy["POST jobs：Legacy 按签名复用或入库"]
  Mod --> Module["POST jobs：Modular 验证来源后仍按计划哈希复用"]
  UploadMod --> Module
  Legacy --> Job["SQLite JobStore → GET 任务与进度"]
  Module --> Job
  Job --> Result["按 Job ID 读取结果、报告或模块 manifest"]
  Job --> Library["重载 Library 按 Session 或 Take 判断单摄归属"]
  Result --> Navigation["return 与结果链接可返回来源页面"]
```

**A · 单摄 Full／Legacy。** 素材卡持有 Session、Video，可附 Take。路由保留前两者，Take 没进页面。回调只发视频、标定、分析配置和 metadata 表单。后端对存在的 Video 不核验录制关联，签名查重后将传入字段存到 SQLite `analysis_jobs.payload_json`，Legacy 同时写 JSON 兼容快照。已有 `return` 的进度链接能回原页。无 Session／Take 的持久化任务仍能经全量列表或 Job ID 查到，单摄 Library 历史、活动进度和结果选择找不到它。当前录制登记的 Video 也不进入只取 upload/旧无 source 的卡片循环，因而不能假定存在另一个正确展示结果的素材卡。源码 S01–S06、S13–S14。

**B · 单摄 Modular。** `prepareModuleVideo` 只按 Video 准备输入快照，页面从查询参数带 `metadata.recording_session_id`，hook 将它送入 `createModuleJob`。`verified_metadata` 从登记会话核对视频，但不会自动派生单摄 Take。新任务会保存 metadata 与 Summary Session，并用模块来源索引指向 SourceSnapshot。计算计划描述源快照、窗口、目标和执行条件，Session／Take 业务归属不参与普通单视频计划哈希。同哈希复用可把旧无归属 Job 直接返给 UI，显式新建虽保存来源，当前 `previousJobId` 仍可能跨来源。源码 S07–S10，隔离实验 P3。

**C · 普通 Upload。** 本地文件先上传获得 Video ID，素材卡的 `videoId` 入口直接复用登记。Full 与 Modular 均支持无 Session／Take 的请求。Library 以 `videoId` 和 Video 登记类别选择上传结果。新的缺来源错误只适用于已显式声明录制的入口或请求，普通 Upload 的创建参数、VID、复用与返回仍沿原链路。源码 S01–S03、S06、S07、S13。

工程任务页的单摄栏目当前以录制／FieldSession 列表为主，分析任务分拆只匹配双摄。建议继续以 Library 的素材历史为产品入口。实现若需要调整工程任务标签，只做最小单摄来源识别，确保可查且不误标成上传，不重做分组 UI。按 Session 查询的 API 与 Library 对 Take-only 历史任务目前存在覆盖差异。源码 S05、S13、S16。

## 5. 根因与本轮验证

| 层级 | 当前观察 | 证据及边界 |
| --- | --- | --- |
| 源码已确认 | Full 录制入口缺 Session 与 Take。Legacy 保留传入值，但不会通过 Video 修复缺失归属或校验冲突。 | S01–S06。顶层 metadata 同时传值和后端验证是两个独立问题。 |
| E2a 实验 P1 | 使用登记正确的单摄 session-only 合成夹具。无来源字段的 Legacy 请求创建 Job 后，GET 仍为空。沿用同配置并仅补顶层 Session，返回同一个无归属 Job。顶层与 metadata 同时提交有效 Session 命中不同签名，生成新 Job。 | `lineage-probe.log` 的 `legacy_metadata_absent_GET`、`legacy_top_only_reuse`、`legacy_verified_fixture_both_fields`。双字段请求由本实验提供有效登记关系，当前 Legacy 分支自身未验证该关系。 |
| E2a 实验 P2 | 独立启动第二个临时 TestClient 场景，外置 Worker 模式且实际未启动 Worker。关联录制的 Legacy Job 从 queued 到 canceled，GET 和新建 JobStore 重读均保留 Session 和 Video。 | `queued-cancel-probe.log`。P1 的取消请求命中已完成任务，日志名 `legacy_canceled` 表示调用，实际状态 succeeded。P2 才证明排队取消。运行中协作取消与失败归属待回归。 |
| E2a 实验 P3 | 同一 Modular 单视频计划，先无声明创建，再携带真实有效 Session。第二次返回原无归属 Job。显式新版本写入 Session，但 `previousJobId` 指向原无归属 Job。新建 JobStore 重读四个 Job 保留各自原始字段。 | `lineage-probe.log` 的两条 `modular_*` 与 SQLite 重读。实验准备了合成 SourceSnapshot 和模型声明，没有模型权重与推理。 |
| E1 与部分 E2a | 从固定 SHA 隔离副本执行五个前端文件 **53 通过**，五个后端文件 **93 通过**。含路由、Library 归属、旧字段、Modular 计划／版本、进度和重复任务已有回归。 | 两份日志及 `verification.md`。前端首次启动时归档缺少本地代理脚本，补齐固定 SHA 同一文件后通过。后端两个依赖弃用警告保留。已有测试未覆盖修复后完整录制链。 |
| 有待验证 | 单摄带 Take 的 Session／Track 关联规则、两引擎冲突与并发、失败与运行中取消、报告定位、浏览器返回和现场样本。 | 修复尚待评审和实施。E2b 与 E3 此轮未执行。旧任务未实际盘点，生产影响数量未知。 |

## 6. 目标来源契约（送审）

| 身份 | 含义及约束 |
| --- | --- |
| Source Identity | 业务来源含类型、Recording Session、可核实的 CaptureTake，以及需要时的 Track／机位。Session 为 `rec_<UTC时间>_<随机6位>`。Take 通过现有源类型与源会话唯一键反查。 |
| Media Identity | Video ID 是登记别名，可被多个 Job 使用。媒体摘要用于比对内容，不能表明某次录制用途。一个 Video 可被多种入口使用，不能据 ID 或 SHA 推定所属 Session。 |
| Analysis Identity | Job ID 独立。Legacy 的输入／配置签名表达运行输入。Modular 计划哈希表达计算计划，来源检验限定 Job 复用和 `previousJobId`，同计算输入仍可复用节点缓存。 |
| Navigation Context | `source/sessionId/return` 帮助选入口和返回页面。发起请求时带上来源声明，服务端从登记对象确定关系，结果和历史按已保存字段回读。 |

**请求与响应。** 录制 Job 使用现有 `recording_session_id` 请求顶层字段与 metadata 对应字段。接受现有任一合法入口。两值同时出现时要求一致。有唯一且匹配的 Take 时，由服务端确定 `metadata.capture_take_id`，且与可用的 Track、Session 所登记的 Video 相容。返回 `recordingSessionId` 和 `metadata.recording_session_id` 一致；保留已验证 Take 和 `videoId`。旧 Session 可因历史模型可选、无 FieldSession 或旧建 Take 失败而没有 Take。有可靠 Session→Video 且没有已声明／可信 Take 时允许 session-only。若声称有 Take 却不存在，或已挂的 Take／轨道与来源冲突，返回明确失败并指导回原录制重新选择。遇到旧 Track 的 `video_id` 为空，仍可用可信的 Session→Video 与 Take→Session 双向证据判断；存在矛盾的 Track 不能靠猜测覆盖。对暂无可靠归属的旧记录保留原样。

**校验顺序。** 先检查声明冲突与所选录制类型，再用 `session_service.get_session` 读取已登记 Session，核对 `session.video_id` 和 Video Registry。以 `get_capture_take_by_source(db, "recording", sid)` 和已存在的 Take ID、`get_tracks_for_take` 核对单摄 Take，关联数据只能来自服务端既有先验。已有双摄单机位及联合分支继续各自校验。单摄验证应避开会修复状态或写文件的会话列表，也不依赖客户端提交的 `session_dir` 确定目标。缺值、未知值、视频／Take 冲突在 Job 写入、上下文持久化与查重复用前拒绝。当前建议沿现有错误响应结构 `{code,message,details}`，缺值／不一致可用 400，找不到可用来源用统一的 404 或现有模块 400 兼容映射。确切 HTTP 契约提交负责人确认。

**读取及兼容。** 旧顶层或 metadata 单边别名继续可读。只有已证明一致的单摄 take-only 可以在只读展示匹配与 Session 查询里解析；保留原来 Task/Result 对象、Job ID 与路径。Session 和 Take 均缺失、别名互相冲突或有多候选时留在原任务／诊断范围，不能因为 `return` 或 Video 相同而自动归档。新 Job 的失败、取消等状态更新保持来源字段。后续有场馆权限服务时在相同业务边界接入授权，当前录制一致性校验不提供跨场馆权限。

## 7. 候选方案

| 维度 | A · 前端小改，Full 同时补传两个 Session 字段 | B · 前后端校验、来源归一化与复用约束 |
| --- | --- | --- |
| 根因覆盖 | 解决主入口遗漏。必须连 metadata 一起传，顶层单独补传已证实会命中原签名。 | 解决入口遗漏、来源互相矛盾、同计划跨归属复用与跨归属前序。 |
| 修改范围 | `NewAnalysisPage` 和组件／序列化测试。API 无结构变化。 | 入口、现有创建分支、一个小范围只读来源解析、Modular 候选选择、必要的列表兼容。现有 API 和 JSON 字段承载，无 DDL。 |
| 向后兼容 | 非录制请求无变化。旧任务原样。旧无 Take 仍可提交。 | 允许合法单边 Session 或可信旧 Take，保持普通 Upload 与双摄路径，未绑定旧结果按原身份访问。 |
| 失败处理 | UI 可提示缺 Session，但服务端 Legacy 无法给出来源错配结果。 | 缺失、找不到、冲突是明确创建拒绝。运行失败的已建任务可保留来源和失败证据。 |
| 一致性与权限 | URL 来源经转发后仍可能被错误归属。没有服务端判断。 | Session／Take／Video 均由登记关系验证。当前仅受已有 API 鉴权约束，场馆隔离由后续权限服务处理。 |
| 测试成本 | 少量 E1 与单一路径 E2a/E2b，仍需补其余服务端场景。 | E1 验归一化与历史分组；E2a 校验冲突、存储和复用；E2b 验两模式、重复分析与导航。 |
| 数据风险 | 不改库结构。不过错误或过时声明仍可写到新 Job。遗漏 Take 也影响已有上下文。 | 不迁移 SQLite 或重写旧 Job。为新 Job 派生 Take 时需确认产物定位和上下文行为；模块事务内查重避免跨归属。 |
| 回滚 | 回滚页面提交补丁。此前已创建的任务仍可由旧代码读取。 | 回滚入口和校验／候选筛选代码，保留已创建 Job 的现有字段及两类产物位置。需在隔离副本读取新旧 Job 并验证回滚。 |

选 B。A 能修复最常见的 Full 界面操作，但无法覆盖已复现的 Modular 复用问题，也不能证明用户输入的来源与实际登记一致。

## 8. 推荐实施范围（待 Propose）

1. **创建入口。** `NewAnalysisPage` 将显式 `source=recording` 与已选 Video、非空 Session 一起交给 Full 和 Modular；缺 Session 先提示回素材。服务端才能确认的 Take 由服务端补足。沿用 `analysisClient.createAnalysisJob`、`analysisModuleClient.createModuleJob` 现有字段，明确二者的等价规范化规则。
2. **服务端归属解析。** `mock_analysis.create_analysis_job` 在 Legacy 单视角预约、签名计算和上下文规划前校验并归一化。Modular 在 `web_sources.verified_metadata` 内复用解析逻辑，保留双摄同步分支。区分 Web 录制声明与老的可信内部入口，核查 `session_service._trigger_analysis` 在 Session 写盘前调用的顺序；若纳入同一保障，使用内部已知 Session 和刚登记的 Video 参数，不能直接要求该调用立即读回尚未落盘的 Video 引用。由 `routes_analysis.create_analysis_job_route` 统一输出来源错误，前端给出可理解的提示。
3. **复用与版本。** Legacy 先将已验证的来源写入 metadata 再计算签名，且已有兼容签名的 Job 只有来源等价才可用。无声明的上传保持旧签名。Legacy 现有 `requestNewVersion` 只跳过复用，不新增版本序号体系。Modular 的 `artifact_store.submit` 继续在事务内按计划哈希选候选，再以已验证的业务来源匹配复用和前序两处；候选不等价或来源缺失时新建 Job，不借无归属任务做前序。无来源调用只复用无来源任务，双摄候选仍由现有绑定及业务归属约束。保留 Plan／SourceSnapshot／节点缓存键，不把 Session 塞进计算身份。显式新版本保持同一来源内的现有语义。
4. **进度、历史与报告。** `GET /api/analysis/jobs` 与 `GET /api/analysis/jobs/{id}` 依旧提供 Job 来源。检查 Session 过滤、`normalizeAnalysisJobSummary` 和 `jobBelongsToRecording` 的一致性，支持可核实的旧单边值。列表存在相互冲突的指针时避免同一 Job 被两个录制卡同时认领。进度页保留导航，查验所返回 Job 是否属于该素材；来源不可判定的历史任务保持按 Job ID 访问。Library 的重新分析从同一素材再次构造录制上下文。结果由原 `jobId`、已有 artifact／report 引用定位。
5. **停止边界。** 录制硬件、全量算法、F 阶段的 PDF 与评分、数据库结构、历史 Job 回填、上传服务改造及第二项 P0 各有自己的实施范围。本次正式工作到 Explore 评审稿为止。

## 9. 验收矩阵

下表是后续实现验收。E1 为类型、纯函数及组件。E2a 在临时 app/control SQLite 和临时产物根上跑真实 FastAPI 请求与重读。E2b 通过浏览器、真实前后端服务和可控夹具验证。E3 可用经批准的真实录制短窗口确认来源与回放，结果仅覆盖来源链路。

| # | 场景 | 层次 | 通过条件 |
| --- | --- | --- | --- |
| 01 | 已知单摄录制 → Full | E1、E2a、E2b | 创建只使用登记 Video，双 Session 字段一致，有可信 Take 则带 Take。原卡可见活动 Job。 |
| 02 | 已知单摄录制 → Modular | E1、E2a、E2b | 读取真实视频快照，Job 来源与 Full 同义，来源不因复用丢失。 |
| 03 | 普通 Upload 两模式 | E1、E2a、E2b | 文件登记、无来源提交、原上传卡和各自结果正常。 |
| 04 | 已有 Video ID 再分析 | E1、E2b | 在录制卡重复进入仍携同一 Session；上传卡复用 Video，无重复上传、无录制归属。 |
| 05 | 创建后重载 | E2a、E2b | POST、列表和 GET 核对同一字段。用新 JobStore／刷新浏览器确认读回。 |
| 06 | 已完成回原录制 | E2a、E2b | 返回 URL、Library 历史、指定 Job 结果／已有报告同源。新 Job 的 Take 产物根可重启恢复。 |
| 07 | Worker 失败仍保留归属 | E2a、E2b | 已校验 Job 进入 failed／interrupted 后仍保留来源、错误和可用结果。创建拒绝不生成错误归属 Job。 |
| 08 | 取消保持归属 | E2a、E2b | queued 和 running 的取消状态经 GET／刷新保持原 Session、Take、Video。 |
| 09 | 同源多次、强制重算与版本 | E1、E2a、E2b | 等价来源且同配置可复用。跨来源与老无归属任务不可复用或成为前序。Modular 同源新版本指向同源前序，同计算输入仍可命中节点缓存。并发同源提交验证现有模块事务。 |
| 10 | 显式录制入口缺 Session | E1、E2b | 可操作提示并能回正确素材重新打开。直接 API 的普通无来源 Upload 仍合法。 |
| 11 | Session 不存在 | E2a、E2b | 来源错误，无脏 Job、名册或上下文写入。 |
| 12 | Session 与 Video 不匹配 | E1、E2a | 服务端拒绝声明，原有 Job 和源数据保持原值。 |
| 13 | Take 与 Session 不匹配 | E1、E2a | 错 Take、冲突 Session 别名或明确冲突轨道均被拒绝。旧 session-only 请求在证据充分时通过。 |
| 14 | 历史任务部分字段 | E1、E2a、E2b | 顶层／metadata 单边别名仍读得出，可信 take-only 可关联，冲突／无字段不强行归档。老报告与退化目录可读。 |
| 15 | 非 Recording 同 Video 场景 | E1、E2a | 只凭 Video 相同不能跨素材归属。录制派生与通用请求之间的 Job 复用不串线。 |
| 16 | 双摄联合与单机位 | E1、E2a、E2b | 联合、多视图绑定、A/B 独立分析和历史分组原行为通过，双摄同步条件不因单摄调整而改变。 |
| 17 | 错误信息可理解 | E2a、E2b | 稳定错误码，前端能提示缺声明、不可用或不一致并返回录制选择。 |
| 18 | 某一路素材 API 失败 | 后续 E1、E2b 独立议题 | 能区分不可访问与真实空列表，其他来源仍可用。当前 `safeList` 返回 []，登记为独立后续项，不扩张本次 Change。 |
| 19 | 真素材来源短窗口 | 可选 E3 | 经批准用既有现场录制短窗口，回读真实 Session／Take／Video 与同一 Job 的回放证据，保留媒体原件。算法质量与正式 F 依各自独立门槛。 |

## 10. 数据、历史与权限风险

- **结果位置会受 Take 影响。** `StorageService.resolve_capture_job_root` 可将新任务产物放到 Take 下，也可能在外盘不可达时走本地降级。后续测试覆盖正常、无目录、不可访问和复启读取。导入后的旧 Job 路径仍用原持久化信息。不要把本次来源修复变成历史结果迁移。
- **名册和上下文也会受 Take 影响。** `plan_context_for_job` 消费 Take，需验证原来绑 Video 的名册与现有正式上下文规则，不调整模型与评分逻辑。
- **删除风险仅据源码识别。** 缺归属旧 Job 可能走上传清理分支，后者在无其他引用时读登记并删除对应媒体。实际结果还受引用检查影响，本轮未执行删除。建议在临时夹具中验证新录制 Job 归属能保护原片；历史无归属资产清理另行评估。
- **旧字段冲突。** 前端归一化可同时保留相互矛盾的顶层与 metadata，后端也未归一化。在读回层兼容单边可信值，写入层拒绝矛盾。校验本机登记仍无场馆授权证明，DEC-011 权限接入独立规划。
- **回滚面。** 无迁移和字段删改，新旧 Job 可共存。主动新建带 Take 的 Job 可能使用不同的合法存储根，回滚验收同时读取旧 uploads 输出、Take 输出和降级输出。旧无归属 Job 的原状态、失败证据与产物不改写。

## 11. 与第二项 P0 的衔接

可复用的边界为服务端确认 Video 与业务来源的匹配、保留稳定 Take／Track 引用、计算缓存与任务归属分开、结构化来源错误及按已保存身份读回历史。预录双摄要继续体现 DEC-010 独立来源类型，避免 P0-01 的 `recording` 分支把它误认成单摄 Session，或者引入要求所有 Take 依赖 `RecordingSession` 的共享函数。双视频配对、机位、PTS、同步/标定、幂等登记与导入策略由第二项独立 Explore，当前只说明兼容接口。

## 12. 后续 OpenSpec 建议

单独 Propose `preserve-recording-analysis-lineage`。优先在 `library-analysis-start` 明确录制入口来源保存与复核，在 `recording-analysis-bridge` 补单摄来源权威和旧请求兼容，在 `analysis-task-management`／`library-item-workspace` 补历史、复用和归属回归。与现有 `recorded-task-grouping` 的关联主要是回归，不重写 FieldSession 分组。检查 `frontend-analysis-mode-creation` 的等价创建契约和 `analysis-artifact-lineage` 的缓存与血缘约束，只有实际变更条款才纳入规格差异。

适合分为四组验收任务：入口携带来源，服务端解析与持久化，复用与前序隔离，Library／报告及双摄兼容回归。第 18 项独立登记。PB-027 提供现有身份和关系，PB-028 提供读取与执行状态，PB-029 接收本轮分级用例。已批准 DEC-006～012 与本方案的探索结果无新增重大冲突。

## 13. Notion 同步记录

在既有「10」登记根因、推荐方案、E1/E2a 证据、待验证项、完整报告及审批边界。通过原 PB-027／028／029 和对应 03／18／08 文档关联，08 记入配套验收范围。具体保存和读回记录见同目录 `notion-sync.md`。任务进度和已批准决策以 Notion 原页面为准。[10｜OpenSpec 能力划分与首批提案索引](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf)

## 14. 负责人审批清单

进入 **Propose** 前，请确认是否选择方案 B 及最小范围，特别是以下取舍。

1. Session 证据充分时接纳旧 session-only；新 Job 的可核实 Take 由服务端补齐；声明矛盾拒绝并保留旧任务读法。
2. Legacy 归一化后签名，Modular 保持计划／节点缓存身份，并在事务中以同来源选择复用与前序。旧无归属任务保留原结果与原链接。
3. 确认结构化拒绝语义、兼容旧自动分析入口与设备双摄回归。工程任务页仅做来源识别所需的小范围调整。
4. 确认 E1／E2a／E2b 预期、E3 是否纳入本 Change 验收，以及素材 API 失败提示单列。

进入 **Apply** 前，单独评审 Propose 的设计、规格和验收项，明确允许修改的文件范围、可用临时数据和回滚路径。通过本 Explore 仅表示已提交方案，实施批准由负责人另行作出。
