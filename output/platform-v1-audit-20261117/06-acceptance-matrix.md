# Platform V1 验收矩阵与研发基线

待评审的验收设计，不是验收通过报告。Notion：[08｜首版验收与独立验证方案](https://app.notion.com/p/414f602574aa810fbbb7ef20ca054aaf)；任务 [PB-029](https://app.notion.com/p/41af602574aa81d38cccf632ee95d96e)。依赖 PB-026 范围稿、PB-030 资产事实、PB-027 对象和 PB-028 流程稿；范围和质量阈值仍待批准。

## 证据口径与本轮实际结果

- E1：源码、单元/组件和 Mock 测试。前端本轮 15 文件 **190 passed**，基于本地 demo 分支，核心旅程文件与 main 无差异；详情和命令见 `frontend-evidence.md`。
- E1/E2a：main@d1b74f0 只读快照的后端两次专项，6 文件 **88 passed / 1 skipped**（1.90s）及4文件 **105 passed**（11.04s），合计 **193 passed / 1 skipped**。首次本地分支的88不重复计数。
- E2a 的实际 HTTP 范围仅隔离 TestClient 下 modular plans/preview、创建/重算/失效计划拒绝、manifest读取，runtime与依赖经 monkeypatch。Video catalog 是直接 route 调用，并非真实HTTP上传。**E2b前后端浏览器真实联调本轮未运行**。
- E3：真实视频/设备端到端。此次只进行媒体存在性、元数据和部分完整SHA核验，没有启动产品做真实双摄完整导入/推理/回放、没有现场相机录制或云边验收；对应单元测试通过不升级为 E3 通过。
- GitHub当前main quality run [43670029841](https://github.com/TuIanL/bsu-pickleball/actions/runs/43670029841) 为 success，SHA为d1b74f0。CI范围有整文件排除；绿灯不覆盖所有能力。
- Python专项使用本机Python3.11.15/既有依赖，非从main lock重建环境；Node/包版本以报告为准。两项后端弃用warning保留在日志，不是功能失败。

测试安全边界：main源码展开至 `/private/tmp/platform-v1-main-d1b74f0`，测试 `conftest.py` 在收集前设置临时数据/DB/上传/输出/模型根，SQLite审计用标准库 `mode=ro` 与 `query_only`，未通过可能建表补列的业务启动入口。未更改原片、权重或真实业务数据。

## 验收矩阵

D为开发软件闭环门槛，F为最终场馆/云边发布门槛；两者命名与排期是建议。E2b/E3列均为待执行条件，没有把测试设计标成已通过。

| ID / 门槛 | 能力与触发 | E1/本轮证据 | E2 前后端集成要验证 | E3 真实视频/设备条件与通过标准 |
| --- | --- | --- | --- | --- |
| A01 D | 单视频上传、复用登记 | VideoService/catalog源码与直接route专项 | 上传→登记→播放→刷新读取保持ID/摘要；文件读失败显式 | 选定真实源，登记内容与源SHA一致；重新打开可播，不能回退Demo |
| A02 D | 已有双摄预录导入 | 双摄对象已有；正式通用配对适配缺口 | 两路选择、角色、幂等导入、已有Take映射；同内容不同usage保留 | 已核验双摄进入同一Take，两路各可回放并可提交同下游；原文件不动 |
| A03 D | 内容/登记/采集身份 | main research_evidence 与 SourceSnapshot，PB-030索引 | 别名不破坏旧Video/Job引用；路径不作跨机器身份 | 已知备份同SHA只提示重复，cam1/cam2与时间基准不被合并 |
| A04 D | Session/Take/Track关联 | schema、catalog/routing/工作区组件通过；F-01源码断点 | 单摄full/modular与双摄提交后Job均回原素材；错配来源拒绝 | 真实Take新旧Job并存，刷新/重启后仍归属正确 |
| A05 D | 来源不可达/部分API失败 | Storage降级测试、Library catch为空缺口 | 区分空库、离线盘、接口失败；其他来源保留 | 受控副本/测试根模拟断盘，不拔真实工作盘；恢复路径后结果重新可读 |
| A06 D/F | Camera注册/编辑/探测 | CameraHub/Camera API已有；本轮未跑设备测试 | 注册ID、状态、失败码与预览端点连接 | F用目标两相机；登记/probe/预览实际画面和配置可核对，无设备不填通过 |
| A07 D/F | 单摄录制 | lifecycle/sync/wizard/console隔离测试通过 | 操作状态、租约、stop/取消/重进，停止结果一致 | F实机启停并生成Video/Take/Track；录像时长、帧率、PTS读测，异常保留原因 |
| A08 D/F | 双摄录制与部分失败 | sync模型/服务/状态测试通过 | 一路断流、停止未知/重试、merge独立状态、重复stop幂等 | F实机两路录制与单路失败；不把partial标两路成功，恢复后登记可审计 |
| A09 D | 源PTS/分片最终时间 | frame_timing/storage/multiview专项通过 | 源帧、PTS/timebase、take时刻与merged时间映射 | 选定片段的源时间/sidecar与播放时刻可对照；名义60fps不替代PTS |
| A10 D | 双摄同步 | 源码、预检/Setup专项与PB-030同步文件核查 | revision变更、确认失效、窗口超出同步域拒绝 | 在覆盖域开始/中/末核对对应事件；误差容限与抽点计划运行前批准，未批准不判质量pass |
| A11 D | 场地标定与空间单位 | Calibration/scene/preflight实现与Setup专项 | 机位、分辨率、revision失配有提示；ft/m显式 | 真实机位独立地面参考点误差记录；阈值待批准，不能将平面映射称3D真值 |
| A12 D | 名册/人物与时间关联 | snapshots/roster、前端确认逻辑存在 | 跳过名册不冒充确认身份；时段变更保留快照 | 对照双视角同源帧，检查遮挡/出入场；身份与指标资格分开，保留历史FAIL |
| A13 D | 提交、排队、claim | 控制面/liveness/orchestration、部分TestClient通过 | 前后端显示canonical与兼容状态一致；重复提交行为明确 | 真实短片段任务能由Worker领取，输入/模型/config/代码标识可追溯 |
| A14 D | 运行取消/竞争 | 源码与相关专项通过 | queued取消、running取消请求/回执、完成竞争 | 真实短片段可取消，终态有事实、无幽灵运行，旧结果不被删除 |
| A15 D | 失败、Worker失联恢复 | liveness/reliability专项通过 | 旧lease回报、心跳超时/PID存活、interrupted界面 | 在隔离进程故障注入，重启后不重复错误发布；恢复时保留最后进度与失败证据 |
| A16 D | 重试/重算/恢复区别 | legacy有界阶段重试、modular冻结计划resume专项通过 | retryHistory/attempt、新Job重算、resume保持planHash | 模型/源缺失可诊断；重算不覆盖旧Job，取消任务不能伪装同ID恢复 |
| A17 D | legacy/multiview/full | 现有joint/late_fusion分发专项通过 | 明确引擎与执行模式，正确门控，禁止静默全迁modular | 真实双摄短窗口完成并披露各产物可用性；流程成功不等于算法质量合格 |
| A18 可选 | modular专项与部分结果 | registry三项实现，modular/runtime专项通过；本机模块表0行 | 来源/模型/计划/节点/manifest与结果界面一致 | 真权重运行所选player/ball/pose能力；partial不生成伪full报告 |
| A19 D | 结果/Artifact持久化 | Storage/Result/Report实现与专项 | 刷新/重启/旧Job回读、manifest缺失、路径降级 | 真实结果文件和登记关系可重开，内容与Job/版本一致；缺产物清楚标注 |
| A20 D | 视频回放和可视化 | 导航/report门控等组件通过 | 源视频跳转、双摄时间映射、人物筛选、无Job显式Demo | 教练能从报告定位同一事件与机位；不拿Demo或其他Job替代 |
| A21 D | 人工复核/报告导出 | 同步/roster/Segment复核已有；通用报告复核/正式PDF CSV缺口 | 追加意见与所批准最小导出格式可用，保持原算法输出 | 真实报告导出再打开可反查源/Job/配置/限制；格式与指标先批准 |
| A22 D/F | 模型和依赖准备 | config/lock/prepare机制存在；本轮环境非lock重建 | 缺权重、坏摘要、能力未ready有明确预检 | 指定操作系统隔离安装，用准备清单记录实际权重/config SHA；不静默下载 |
| A23 D/F | 本地重复运行/部署 | 脚本与路径变量已有，当前两DB快照事实核查 | 不同cwd不误选DB/数据根，显式配置后重启读取一致 | 第二隔离运行根按同清单复现软件闭环，允许浮点容限由负责人事先批准 |
| A24 F（D契约） | 云边节点、派发、回报、离线 | 目标契约草案，未实现/未测试 | 模拟重复派发、乱序回报、cancel/complete竞争、离线对账 | 真实边缘+云在断网/恢复下不重复执行；资源权限隔离；模型版本与节点可追溯 |
| A25 F（D设计） | 场馆/用户/权限/监控 | 当前实例Token，缺完整多用户主体系 | 设备与数据跨场馆授权、节点故障/磁盘健康 | 多角色只见授权资源，撤权/节点身份与升级回滚实测，指标另审 |

## 当前 CI 排除两组的处理

main `.github/workflows/quality.yml:64-66` 整文件忽略 `test_hybrid_ball_regression_fixture.py` 和 `test_sync_recording.py`。历史引入提交 `e365e008695d97af90208d7dc0445e665b10ffae` 的理由是固定 `/Volumes/...` 真实素材路径不适合云端 runner；这解释当时选择，不表示今天每个用例仍依赖外盘。

本轮main实际执行上述两文件所在专项：hybrid前三项使用仓库fixture；只有固定真实60s产物项因指定位置不存在跳过。其提示“real capture volume is not mounted”不能推导当前Elements未挂载，Data Agent已证明实际盘可访问。sync大量服务/模型测试依赖Mock，Integration段主要核FFmpeg可用；通过不等于RTSP双摄现场验收。

建议下一Change移除整文件粗粒度排除，将可移植单元放普通CI；私有素材/设备测试显式标记并用配置locator/manifest、受控本地或自托管作业执行。输出实际运行数、skip原因与素材指纹；FFmpeg不可用与素材缺失分别表示，不用跳过换取验收通过。当前main已修Ubuntu24.04/Python准备和-rs，历史旧runner风险只留历史记录。

## 可执行验收安排与报告模板

先批准范围与门槛→选择PB-030已核验Take及同步有效域→冻结媒体/PTS/同步/标定/名册/窗口/代码/模型→隔离环境前后端联调→真实短窗口端到端→现场设备与云边另阶段验证。此轮不擅自挑选一个片段作为最终产品验收集，也不运行全片推理。

每个验收记录至少含 case_id、版本/环境、source asset与usage、Take/Track/Job、窗口/时间基准、同步/标定revision、模型/config摘要、操作步骤、expected/actual、日志/产物、E1/E2/E3等级、执行者/复核者、通过/失败/跳过/未测及原因。测试执行者不自动充当负责人批准人。

当前0项真实设备/云边E3由本轮证明通过；历史已存在结果及FAIL单独保留。PB-029交付的是此矩阵和研发基线，负责人验收前任务不得标已完成。
