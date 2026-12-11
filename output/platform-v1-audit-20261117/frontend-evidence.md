# 前端能力与用户旅程核验（PB-026 / PB-028 / PB-029 证据）

对应 Notion：[01｜产品定位与功能范围](https://app.notion.com/p/414f602574aa8152b02cde30eb92e51c)；[08｜平台级验收矩阵](https://app.notion.com/p/414f602574aa810fbbb7ef20ca054aaf)。本文件提供本地核验依据，任务状态以 Notion 为准。

核验日期：2026-11-17（America/Los_Angeles）。当前工作区 HEAD：`f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb`；PB-025 指定基线：`d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`。执行角色：Frontend Agent，并承担该范围的 QA 核验；没有独立设备验收者。本次没有修改业务代码、连接真实 API 执行写操作、操作原始素材或数据库。

本报告的源码引用均相对仓库根目录。源码证明存在实现；组件测试证明隔离条件下的行为；二者均不自动证明真实设备和视频下可用。

## 1. 当前产品入口与模块分类

实际路由集中于 `src/app/AppRouter.tsx:69-138` 和 `src/app/router.ts:53-258`。主导航已为比赛库、现场采集、教学助教、设备管理（`src/components/platform/AppSidebar.tsx:22-29`）。`/workspace` 已映射至比赛库（`src/app/router.ts:58-60`），不宜重新规划一个平行的素材工作台。

| 分类 | 当前页面/能力 | 当前事实与证据 | 规划含义 |
|---|---|---|---|
| 核心素材入口 | LibraryPage / LibraryItemWorkspace | `libraryAdapter.ts:335-343` 组合 Video catalog、单摄、双摄会话与 Job；`LibraryItemWorkspace.tsx:121-186` 选择历史结果、阻止跨素材 Job、引导专项结果 | 保留现有来源适配层，补身份与失败可见性 |
| 核心分析创建 | NewAnalysisPage | 单个 File 或已有 videoId；实际调用 uploadVideo 和 createAnalysisJob；`NewAnalysisPage.tsx:30,114-168,250-255` | 已有上传分析，不列从零建设；尚无双文件配对导入 UI |
| 核心双摄分析 | MultiViewAnalysisSetupPage | Take 反查 SyncRecordingSession；双路视频、同步、四角、网高/控制点、名册和 Job；`MultiViewAnalysisSetupPage.tsx:388-451,637-757` | 复用现有双摄闭环；预录导入需接好现有会话/Take契约 |
| 核心任务进度 | AnalysisJobPage / AnalysisTasksPage | full 与 modular 展示分支，取消、进度、失败/失联、执行轨迹和历史尝试；`AnalysisJobPage.tsx:27,266-336` | 保留完整生命周期与诊断，不把“再次分析”混同原任务恢复 |
| 核心结果消费 | VisionPage / ReportPage / 球路/落点 | 真任务读取 Job、report、result；缺报告/无证据显示显式状态；`ReportPage.tsx:154-228`、`VisionPage.tsx:668-753` | 可形成结果复盘主线，仍需真实视频质量门 |
| 设备管理 | CameraHubPage | 注册、更新/删除、probe、preview，并保留单摄录制和 FieldSession 管理；`CameraHubPage.tsx:59-104,323-390` | 现有能力保留；生产设备可靠性为实测项 |
| 现场核心 | CaptureHome / Wizard / Console | Console 根据 camera_setup 统一单/双摄，启动、停止、取消、停止未知恢复、事件和计分；`CaptureConsolePage.tsx:97-125,172-196` | 不能重列“新建单/双摄采集”；开发阶段验证兼容，现场阶段补设备E2E |
| 辅助配置 | SyncCalibrationWorkbench | 读取 Take、双路 registered video、source_pts，锚点编辑/导出；`SyncCalibrationWorkbenchPage.tsx:289-305,477-484` | 正式分析前置；锚点来源与版本保留 |
| 辅助复核 | ScoringCalibrationWorkbench | 依 Take.video_ids、Segment、人工标注包进行回合抽样/全量队列；`ScoringCalibrationWorkbenchPage.tsx:90-139` | 可选的结构化复核工具，不代表通用报告审批已存在 |
| 开发诊断 | AnalysisDetails / MultiviewObservability / technical view / run trace | `AppRouter.tsx:90-101`、`LibraryItemWorkspace.tsx:153-186`、`AnalysisJobPage.tsx:350-365` | 留作运维/分析人员二级入口，不强迫运动员理解流水线 |
| 展示旁路 | ShowcaseDisplayPage | 调用真实 showcase runtime/streams，流失败可回退 preview；`ShowcaseDisplayPage.tsx:13-45` | 不是纯静态假页面，但属于实时展示旁路，不等同录制后权威结果 |
| 静态演示 | Landing / Hardware / Training / 无Job的Vision和Report | Landing读demoData并显示固定82分（`:4-9,50-54`）；Hardware明确模拟（`:31,80-83`）；Training读demoData且教学视频占位（`:6,31-48,62-75`）；无Job的Report用demo（`:88-89`） | 保留历史/演示，正式验收不得据此计真实能力 |
| 新增教学助教 | PbCoachAgent / coach API client | `coachAgentClient.ts:31-33` 当前默认live，显式demo回剧本；顶部旧注释仍写demo默认（`:4-8`） | 已新增实际API接入口，不可一概称静态；实际后端可用性、调用与输出正确性另验 |

`git diff --stat d1b74f0..HEAD -- src` 显示 16 个文件变更，1841 行新增、4 行删除，集中在教学助教面板、相关客户端/上下文及报告/导航接入。Library、采集、同步和分析创建等核心前端并未在这一差异中整体重写。旧文档与当前HEAD冲突时，应区分“后续新增助教”与PB-025已有平台基线。

## 2. 已有共用机制与真实缺口

### 已有机制，建议保留

1. 比赛库按三种来源展示，不按 Job 反推所有资产；其 upload 卡来自 Video catalog，单摄/双摄各保持 source ID（`libraryAdapter.ts:335-479`）。这已经是适配层，不需要先新建完整媒体服务。
2. 单摄录制和 upload 的分析入口复用已有 NewAnalysisPage；双摄主入口取 Take 的协同分析，另有 A/B 单独分析（`libraryAnalysisRouting.ts:48-92`）。素材工作区保留 `return`，任务结束回原素材（`NewAnalysisPage.tsx:171-180`）。
3. 再次分析期间旧 completed 结果保持可选，不由 active Job 顶替；modular-only 不冒充完整报告（`libraryAdapter.ts:271-290`；既有测试 `libraryAdapter.test.ts:248,422-436`）。
4. 真任务报告不由前端拼一个近似报告；只消费 `/report`，缺失时显式显示（`AnalysisDetailsPage.tsx:515-519`、`ReportPage.tsx:203-225`）。报告可用性需要 completed、manifest 和至少一类真实证据（`reportCapability.ts:71-105`）。
5. 名册确认分 candidate、P槽位与正式Player_N，默认可跳过；跳过不阻塞普通分析，但不能产生已确认身份结论（`AnalysisRosterConfirmation.tsx:24-36`）。

### F-01：单摄录制“完整分析”创建时丢失来源关系（源码证据成立，未真实E2E复现）

触发：比赛库单摄 recording 卡 → 开始/再次分析 → full 模式提交。入口传 `sessionId`（`libraryAnalysisRouting.ts:73-80`），但 full 提交只传常规metadata、videoId、calibrationId等，未带 recording_session_id / capture_take_id（`NewAnalysisPage.tsx:154-168`）；专项分支反而传了 recording_session_id（`:443-444`）。比赛库判定 recording Job 归属只按 session 或 take（`libraryAdapter.ts:304-309`），不按 videoId。

Backend Agent 交叉核对：`backend/app/services/mock_analysis.py:280-363` 不从 Video 自动补来源；`backend/app/services/job_orchestration.py:618,624` 直接采用 payload.metadata 和 payload.recording_session_id；VideoMetadata 只有 source/path 等，没有 Take/Session 字段（`backend/app/schemas/video.py:16-27`）。因此可出现 Job 执行存在、录制素材历史/进度却不关联的缺口。建议下一批最小修复补齐来源契约并验证三个入口一致，不做数据迁移。验收：同一 recording full 与 modular 都归入原素材，刷新后仍可回溯；未重复创建 upload卡，旧结果可用。

### F-02：预录双视频缺少通用配对导入入口（源码事实）

NewAnalysisPage 使用单个 File、`files?.[0]`（`:30,255`）；没有在已路由创建页发现选择两份任意视频并绑定既有 Session/Take/Track 的 UI。当前双摄分析和同步工作台依赖 SyncRecordingSession 的 registered_video_ids / camera_slots（`MultiViewAnalysisSetupPage.tsx:423-455`、`SyncCalibrationWorkbenchPage.tsx:289-305`）。这不说明双摄素材没有采集或不能使用；历史脚本/导入机制由资产与后端审计补证。

建议：在 PB-030 确认现有登记机制后，为“选择已登记资产、指定机位与已有/新场次、确认时间基准”补最小接入口，输出继续使用既有 Take/Track 与来源适配契约；不把内容SHA、物理cameraId、cam_1角色和SourceSessionId混为一谈。

### F-03：失败来源降级为空列表，用户难区分“没素材”与“取不到素材”（源码事实）

`libraryAdapter.ts:325-342` 为每个来源 safeList catch→console.warn→[]；`LibraryPage.tsx:66-80` 总失败也只置空；CameraHub加载失败静默保持空（`CameraHubPage.tsx:158-166`）。可容错保留其他来源，但缺“该来源读取失败/重试”的用户可见状态。建议保留局部容错并加来源诊断，验收API断连与真实空库呈现不同状态，其他来源继续可用。

### F-04：结果导出不能据页面存在宣称完整交付（范围核查）

确证当前前端有运行轨迹 JSONL 下载（`AnalysisJobPage.tsx:350-365`）、同步锚点 JSON 导出（`SyncCalibrationWorkbenchPage.tsx:477-484`），以及产物读取。当前 ReportPage 与 PB报告布局中未发现通用可复现 PDF/CSV 报告导出流程。因此 V1 “导出”需负责人选择最低交付格式；不能将诊断文件下载算作运动表现报告导出完成。

### F-05：部分产物语义需按引擎区分（事实与目标）

modular 结果有 completeness=partial/none、每节点状态、质量与可用性，终态保留产物可看（`ModularAnalysisRunView.tsx:30-54,63-98`）。完整报告门控要求 completed；并非任意 failed/partial full Job 都可形成完整报告（`reportCapability.ts:80-90`）。目标应保留已完成证据并明确不足，不跨引擎捏造一个统一“全部成功”。

## 3. 引擎、身份与时间的产品语义

`analysisModeConfig.ts:3-9` 已区分完整比赛、人员检测、球检测、姿态、自定义；`analysisModuleClient.ts:15-30` 从 Video 或 Take 准备来源、预览后提交 `analysisEngine: modular_v1`；`useModularAnalysisCreation.ts:71-101` 进行模型准备、计划校验并采用来源实际fps。modular当前公开能力为player.detect、ball.detect、pose.sequence（`analysisModeConfig.ts:11-18`），球检测明确为逐机位二维观测，不承诺三维球路。完整分析仍走既有创建路径；双摄full显式 `executionMode: joint_tracking_v2`（`MultiViewAnalysisSetupPage.tsx:734-753`）。本轮不决定废弃 legacy_v1 或把 full 全迁 modular。

注意UI的60fps默认值是表单缺省：NewAnalysisPage `:50`、CaptureConsole `:82`、CameraHub `:101-102`、RecordingAnalyze `:130`、MultiViewSetup `:719` 都不能作为素材实测规格。同步工作台则要求source_pts（`SyncCalibrationWorkbenchPage.tsx:294-295`）；V1应展示实测fps与时间基准，区分标称/表单值，且保留多机位原始PTS映射。

## 4. 建议用户角色（待负责人批准）

| 候选角色 | 实际价值 | 使用频率建议 | 所需能力与当前边界 |
|---|---|---|---|
| 视频分析操作人员（建议首要用户） | 将真实素材可靠转为可复核结果；最容易检验整个业务闭环 | 每场导入/配置/运行/核验 | 比赛库、双摄绑定、同步标定、名册、Job、错误恢复、复盘导出；当前最接近已有页面 |
| 教练/训练人员 | 基于真实片段与身份讲解移动/站位/技术问题 | 每次训练后与阶段复盘 | 报告、视频证据跳转、缺证据提示；训练计划和助教可选，质量不能代替真实证据 |
| 场馆/设备管理员 | 保持机位与录制可用，减少素材丢失 | 场馆部署后每次开场和异常时 | CameraHub、Session/Wizard/Console、存储与采集状态；设备可靠性仍需现场验证 |
| 运动员 | 查看本人表现和训练建议 | 每场/每周 | 只需可解释报告及原视频定位；Player_N不等于已经实现跨场个人账号 |
| 系统运维 | 处理依赖、权重、Worker、存储和云边节点故障 | 持续监控/故障时 | 当前有runtime/trace/log和technical；集中节点/版本/权限管理不能由现有页面推定已实现 |

建议将分析操作人员作为开发期首要用户，教练作为结果价值验收者；替代方案是教练兼操作人员，但会增加配置步骤的简化要求。该选择尚未批准。

## 5. 当前与目标用户旅程

```mermaid
flowchart LR
  V[单份已拍视频] --> U[现有上传或videoId复用]
  U --> N[NewAnalysisPage 标定和名册]
  N --> J[现有Job与Worker]
  C[固定摄像机] --> D[CameraHub探测预览]
  D --> F[FieldSession和CaptureConsole]
  F --> R[停止后视频注册与Take]
  R --> L[比赛库三来源适配]
  L --> N
  L --> M[双摄Setup与同步工作台]
  M --> J
  J --> Q[进度与错误诊断]
  Q --> W[原素材历史与结果版本]
  W --> P[真实报告与视频复盘]
  PP[任意既有双摄文件] -.待接通现有导入契约.-> R
```

开发期目标旅程：找到已拍真实双摄 → 按已有机制登记资产并绑定场次/Take/Track → 实测时间基准与同步 → 恢复/确认机位、标定和人物 → 明确分析窗口/模型准备 → 提交Job并可见进度 → 失败可诊断/取消可追溯 → 持久化结果和原素材历史 → 教练/操作人员核对证据 → 按批准格式导出。现场期前段替换为设备注册/预览/实际录制，后半段沿用同一业务对象和分析能力。

## 6. 前端范围建议（不是已批准产品决定）

| 范围 | 能力 | 必要性/依赖 | 交付条件 |
|---|---|---|---|
| V1必需（开发期） | 既有双摄导入与来源映射可见 | 直接决定真实软件闭环；依PB-030和后端登记契约 | 两路内容与机位、时间、Session/Take/Track不丢失；页面可回放与追溯 |
| V1必需（开发期） | 统一素材→配置→Job→结果历史 | 复用Library/Setup/Worker；补F-01 | 三来源入口都保持来源、历史和返回路径，刷新后不丢 |
| V1必需（开发期） | 同步/标定/名册及不足提示 | 决定多摄和个人结果可解释性 | 同步失效阻断权威双摄；跳过名册显式缺身份；冻结配置版本可追溯 |
| V1必需（开发期） | 进度、失败、取消、失联与产物可用性 | 避免空白与假成功；依Job状态契约 | 代码/集成/真实视频三层分别验收，错误可见 |
| V1必需（开发期） | 结果回放、真实报告、批准格式导出 | 教练可实际复盘 | 从真实任务到原视频时间定位，不能回退演示数据；格式与最小指标待批准 |
| V1必需（现场阶段） | 已有Camera和单/双摄采集的设备验证 | 最终产品端到端的既有前段 | 两真实设备、实际fps/丢帧/停止恢复/断流/存储异常验收 |
| V1可选 | player/ball/pose模块化专项、已有人工标注复核、showcase、教学助教 | 已有实现，可独立消费；不能阻塞主线 | 分别证明模型与产物、人工写入追踪、旁路降级、助教引用真实证据 |
| 后续 | 多场馆/用户权限/节点与版本控制、跨场运动员历史 | DEC-008云端目标，当前前端不能证明已存在 | 先批准最小云边接口，后落服务与管理UI |
| 暂缓 | 训练进展占位正式化、TENG/IMU融合、科研专属标注/证据包扩展、智能判罚 | 非软件分析闭环前置；历史记录保留 | 独立价值/证据和负责人批准后再排期 |
| V1不承诺 | 所有视频达到1080p60；二维球检测等于3D球路；检测ID等于跨场实名；自动裁判准确率；研究结论由UI推定 | 缺当前实测/产品决策 | 明确功能边界，禁止虚假成熟度 |

## 7. 本轮前端验证结果与验收矩阵

已运行命令：

```sh
npm test -- src/app/AppRouter.test.tsx src/app/router.test.ts src/services/libraryAdapter.test.ts src/services/libraryAnalysisRouting.test.ts src/pages/AnalysisModeCreation.test.tsx src/pages/MultiViewAnalysisSetupPage.test.tsx src/pages/CaptureConsolePage.behavior.test.tsx src/pages/CaptureWizardPage.test.tsx src/pages/AnalysisErrorStates.test.tsx src/pages/AnalysisResultNavigation.test.tsx src/components/library/LibraryItemWorkspace.test.tsx src/services/analysisClient.test.ts src/services/reportCapability.test.ts src/hooks/useModularAnalysisCreation.test.tsx src/pages/dualCameraCapture.test.ts
```

执行记录（不是保存的原始终端日志）：Vitest v4.1.6，15 个测试文件通过，190 项测试通过，用时 5.95s，退出码0。初次运行未将 stdout/stderr 重定向至文件；`frontend-targeted-tests.log` 只保存命令、工具调用标识及观察结果，不复原原始输出。测试在jsdom/Mock请求下执行；例如 `AnalysisModeCreation.test.tsx:5-7`、`MultiViewAnalysisSetupPage.test.tsx:21`、`AnalysisResultNavigation.test.tsx:10` 显式mock服务。没有启动业务服务器、录制设备或全片推理。该结果不能填入“真实前后端集成通过”列。

| 验收项 | 代码/本轮隔离测试 | 前后端集成 | 真实视频/设备E2E的必要证据 |
|---|---|---|---|
| 三来源Library与版本选择 | 已读代码；adapter、routing、workspace所列测试通过 | 本轮未运行 | 同一真实素材多Job刷新后归属不丢，旧结果继续访问 |
| 单视频上传/复用 | 创建/客户端相关所列测试通过 | 本轮未运行 | 实测规格登记、上传后内容SHA不变、可播放、生成Job |
| 双摄预录导入 | 通用双文件UI缺口；历史机制由PB-030补证 | 本轮未运行 | 两路分别可回放、角色/来源/TakeTrack保存，原始文件不改动 |
| Camera注册/探测/预览 | 已读代码；本轮未运行CameraHub专门测试 | 本轮未运行 | 两实际cameraId探测与预览，状态/实际规格可见 |
| 单/双摄采集 | 已有统一runtime；所列wizard/dual/行为测试通过 | 本轮未运行 | 停止/取消/重进/断流/存储满/仅一路可用等现场证据 |
| 双摄同步/场地标定 | 已读source_pts与发布门控；Setup所列测试通过 | 本轮未运行 | 锚点跨时段、失效重确认、标定版本与影像机位一致 |
| 人物名册与时间关联 | 已读候选/槽位/Player分离与跳过语义 | 本轮未运行 | 身份框对应真实帧/机位/时间，跳过无虚假个人指标 |
| Job生命周期 | 错误/导航/创建所列测试通过 | 本轮未运行 | Worker执行、取消检查点、失败/失联恢复、再次分析历史 |
| modular专项 | 计划/创建Hook所列测试通过 | 本轮未运行 | 实际模型准备、每节点产物质量/可用性；不冒充full报告 |
| 结果与报告 | 门控/错误导航所列测试通过 | 本轮未运行 | 真实结果持久化可重新读取，视频时间跳转正确，缺产物可见 |
| 报告导出 | 仅诊断JSON/JSONL有源码证据；正式报告格式未决 | 本轮未运行 | 负责人批准格式后导出与页面/证据字段一致 |
| 云边管理界面 | 当前路由未证明集中节点/版本/权限管理 | 本轮未运行 | 最小契约/断网本地可用与回连同步；另阶段验收 |

现有测试未覆盖 F-01 的跨页提交→后端存储→Library归属链路，190项通过不抵消该源码缺口。

## 8. 需要负责人决定的产品项

1. 首要用户：建议分析操作人员，教练负责结果价值验收；替代为教练兼操作人员。
2. V1报告最小指标与导出形式：建议先按已存在真实证据支持的轨迹/移动/区域结果定义，缺证据显示不足；PDF、CSV、JSON或分享页面由负责人选择，不自行承诺全部。
3. V1开发验收与正式场馆验收分两道门：建议预录软件闭环先验收，既有现场采集另做真实设备门；最终是否将全部云端管理纳入同一期由负责人批准。
4. 可选专项与教学助教的范围：保留已有入口和历史成果，是否进入正式V1需对应可用性与证据验收。
5. 现场自动分析策略：当前Console支持auto_analyze与录制后询问；默认策略需根据实际模型耗时、名册/同步前置和场馆操作角色确定。

本报告只为Notion正式产品文档和验收矩阵提供可复核证据，不独立维护PB任务完成状态。PB-026/027/028/029/030是否验收通过以Notion任务库及负责人批准为准。
