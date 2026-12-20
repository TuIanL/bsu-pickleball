# 验收矩阵：preserve-recording-analysis-lineage

共 68 项，编号 A-01～A-68。A-11 / A-12 / A-13 / A-17 / A-19 为按 DEC-014 增补（标 ★）。本矩阵列出 Apply 后的计划验收，本轮无实施验收结果。

| ID | 场景 | 触发条件 | 期望结果 | 任务 | 级别 |
|---|---|---|---|---|---|
| A-01 | Legacy Full 创建并归属录制 | 从录制页对已停止录制发起 Full 分析 | Job 的内部 `recordingSourceSnapshot` 与登记 Session/Video 一致；公开投影指向相应素材，素材历史可见 | 1.4 2.1 6.5 6.6 | E2a/E2b |
| A-02 | Modular 创建并保持计划身份 | 同 A-01，改走 `modular_v1`，对同一规范计算请求比对改动前计划 | 内部业务快照正确持久化；`plan_hash` 和节点缓存键按原算法产生，业务快照不参与 | 1.4 2.1 3.7 3.8 | E2a |
| A-03 | 普通 Upload 无来源仍合法 | 上传视频直接创建分析，不带 session/take | 创建成功；`recordingSourceSnapshot.kind=upload`、`provenance=none`、`sourceStatus=upload`；不与任何录制来源等价 | 1.4 2.1 3.4 6.6 | E1/E2a |
| A-04 | 声明的来源缺必要信息 | 有效 Take 能定位所属会话，但请求缺实际输入 Video，且登记不足以唯一确定本次输入 | HTTP 400 `recording_source_required`；不创建 Job | 1.6 2.2 2.3 | E1/E2a |
| A-05 | 声明的登记对象不存在 | 分别提交不存在的 Session、Video 或显式 Take ID | HTTP 404 `recording_source_not_found`；不创建 Job | 2.2 2.3 | E1/E2a |
| A-06 | Video 不属于该 Session | Session 与 Video 均存在，Video 不在该 Session 登记视频集合内 | HTTP 409 `source_ownership_mismatch`；不创建 Job | 1.2 2.2 2.3 | E1/E2a |
| A-07 | Take 与 Session 不匹配 | Take 存在但不属于请求 Session | HTTP 409 `source_ownership_mismatch`；不创建 Job | 1.2 2.2 2.3 | E1/E2a |
| A-08 | 来源登记或已登记存储不可访问 | 向有/无 Modular 权威绑定和 Legacy 的创建入口注入登记查询异常/超时；另设已有任务所登记的卷离线 | 新请求返回 HTTP 503 `recording_source_unavailable`；已有产物读取返回 `location_unavailable`。无零 Take 降级或本地回退 | 1.3 1.5 2.2 2.3 | E1/E2a |
| A-09 | 未显式声明 Take 且查询确认零 Take | 请求没有 `capture_take_id`；Take 查询成功返回零条；Session↔Video 已核实 | 允许 session-only，`captureTakeId=null`、已核实声明来源。查询异常或显式 Take ID 不适用此路径 | 1.3 2.1 | E1/E2a |
| A-10 | 唯一 Take 被补齐 | 该 Session 恰有 1 个 Take，登记 Video 与输入匹配；对照组 Track 的 `video_id` 分别为空和不匹配 | 唯一 Take 被补齐；Track 空 Video 不产生冲突，非空且不一致才按原规则拒绝 | 1.1 1.2 | E1/E2a |
| A-11 ★ | 异源或冲突首条不遮挡同源候选 | 构造 3 条同签名记录：Job A 顶层 Session 与 metadata 冲突；Job B 已重新核验同源；Job C 异源 | 跳过 A 和 C，复用 B。候选多于查询首条，且不得改写候选 | 1.2 3.1 3.3 3.5 | E1/E2a |
| A-12 ★ | 异源候选全部不可用则新建 | 同签名候选仅异源/无来源 | 新建独立 Job；旧 Job payload 与状态不变 | 3.2 3.4 | E1 |
| A-13 ★ | 不可复用状态排除后稳定选择 | 同签名、同来源有 `succeeded`、`canceled`、`failed`、`interrupted` 候选 | 只选择 `succeeded`；重复调用和重启后选择一致。可复用状态并存见 A-61 | 3.2 3.3 | E1 |
| A-14 | Take 多候选拒绝且查询有界 | 同一 `(source_type, source_id)` 含 2 条以上 Take，包含无唯一约束的历史结构 | 最多读取足以判断多候选的 2 条；HTTP 409；不自动选择、不回填、不降级 | 1.1 1.3 | E1/E2a |
| A-15 | 签名无法证明等价不复用 | 旧候选签名缺失或与当前不同 | 新建独立 Job；不改写旧签名。旧任务仍可见，其来源状态独立于签名可证性 | 3.2 3.4 6.3 | E1 |
| A-16 | 单摄省略 camera_slot 合法 | 请求省略 slot，分别使用能唯一核实机位及无法唯一核实的登记；另测显式 slot 匹配、不匹配及非法枚举值 | 均保持合法省略语义；登记唯一时派生内部 slot，无唯一结果保留未指定。显式匹配成功、不匹配 409、非法枚举 422 | 5.1 3.5 | E1/E2a |
| A-17 ★ | 默认视图不能充当来源身份 | 请求只带有效上传 Video ID 与 `camera_slot=cam_1`，未声明 Session 或 Take | 按既有 Upload 路径成功，不声称录制归属；不把默认/孤立机位写进业务来源。声明录制但缺信息走 A-04 | 5.1 5.3 2.1 | E1/E2a |
| A-18 | 双摄 A/B 绑定回归 | 双摄 Parent/Child 路径分别用有效和与既有登记/标定不一致的权威绑定发起 | 保持既有双摄验证与 Parent/Child 语义；有效 Parent 记录完整 `(video_id, slot, camera_id)` 集合，冲突按既有规则拒绝 | 5.2 5.3 | E1/E2a |
| A-19 ★ | HTTP 400/409 machine code 兼容 | 真实 API 契约或客户端接口夹具分别返回历史 400 与新 409 且同 code，并覆盖其他 400 | 客户端结构化读取 code/details，400/409 的同一 code 提示回录制页重新发起；其他 400 走通用分支。纯组件回归计入 E1 | 6.1 6.2 6.4 | E1/E2a |
| A-20 | 内部自动分析创建并带来源 | `auto_analyze_after_stop=true`，`rally_context_enabled=false` | 任务创建；`recordingSourceSnapshot.provenance=verified_internal`、`declaredBy=session_stop`；metadata 含 `recording_session_id`；`auto_analysis_job_id` 非空 | 4.1 4.2 | E1/E2a |
| A-21 | 自动分析失败不影响停录 | 令创建入口抛错 | 录制状态 `completed`；`auto_analysis_job_id=null`；Session 快照落盘成功；`write_capture_metadata` 执行；错误仅进日志 | 4.3 | E1 |
| A-22 | HTTP 伪造内部来源无效 | 在 `metadata` 中加入 `trusted=true` / 伪造 `session_dir` 等字段 | 不获得内部信任；仍走 HTTP 来源核验；伪造字段不进入 `recordingSourceSnapshot.provenance` | 4.1 4.4 | E1/E2a |
| A-23 | rally_context gate 开/关 | 分别以 `rally_context_enabled` 开、关执行停录 | 开：不自动创建，等待确认入口（既有行为）；关：自动创建并按 A-20 带来源 | 4.2 4.4 | E1 |
| A-24 | E2b 由 QA Agent 隔离执行 | Apply 后按 D-10 执行 | 真实前后端 + 临时 SQLite + 临时存储根 + 合成夹具；归档请求/响应、DB 查询结果、浏览器证据；负责人审阅后签字 | 7.2 7.3 | E2b |
| A-25 | 素材同源选择和直接访问分开 | 某录制同时存在同源多版本、异源与未知 Job；尝试从素材入口打开异源 Job | 工作区只列出同源任务，保留同源版本选择；异源/未知结果及报告不当作当前素材结果；按 Job ID 的合法访问照常 | 6.3 6.5 6.7 | E1/E2a |
| A-26 | Take 定位优先且不参与来源身份 | Take 与 Session 的服务端登记位置均有效 | 选中 Take 登记位置；请求 metadata 路径不影响来源判定或位置 | 1.5 4.2 | E1/E2a |
| A-27 | Modular 同计划同来源复用 | Modular 两次提交相同 `plan_hash` 和等价来源，第二次未要求新版本 | `ArtifactStore.submit` 从完整记录读取业务快照并返回同源且符合状态资格的原 Job | 3.7 3.8 | E2a |
| A-28 | Modular 同计划异来源新建 | Modular 两次提交相同 `plan_hash`，但 Session/Video/Take 业务身份不同 | 第二次创建独立 Job；其内部快照单独持久化，原 Job 不变 | 3.7 3.8 | E2a |
| A-29 | Modular 同源新版本关联前序 | 已有一个同源与一个较新的异源同计划 Job，再提交同源新版本 | 新 Job 的 `previousJobId` 指向同源前序 | 3.7 3.8 | E2a |
| A-30 | Modular 异源新版本不串链 | 只有异源同 `plan_hash` Job 时提交新版本 | 新 Job 的 `previousJobId` 为空；异源 Job 不变 | 3.7 3.8 | E2a |
| A-31 | 计算缓存与 Job 身份分离 | 不同录制来源的 Job 消费符合既有缓存合同的同一计算输入 | 符合条件时可共享不可变计算产物；Job、recordingSourceSnapshot 与版本链仍独立；来源不进入 `plan_hash`/节点缓存键 | 3.7 3.8 | E1 |
| A-32 | 一致的旧来源声明可重核验 | 历史 Job 无业务快照，完整旧声明一致且 Session/Video/Take 重核验通过 | 可参与同源比较并得到已验证公共投影；旧载荷未回填 | 1.4 3.5 3.6 6.6 | E1/E2a |
| A-33 | 冲突或不可证旧声明保持未知 | 历史 Job 顶层与 metadata 声明冲突、来源声明全缺失或 fingerprint 与规范身份不符 | `sourceStatus=unknown`；不复用且不归入任一录制历史；一般任务列表仍可读取 | 3.5 3.6 6.3 6.7 | E1/E2a |
| A-34 | 审计字段不参与业务身份 | 规范身份相同，但 provenance 与 declaredBy 不同 | 判定相等、fingerprint 一致；slot 规范化详见 A-60 | 3.5 3.6 | E1 |
| A-35 | 新请求重复来源字段冲突 | 分别用顶层/metadata 的 Session 或机位冲突，以及 Modular 权威绑定与 metadata 的 Take 冲突 | HTTP 409 `source_ownership_mismatch`；不创建 Job，不任选字段 | 1.6 2.2 2.3 | E1/E2a |
| A-36 | 单入口声明可归一化 | 只在一个契约允许入口声明完整来源，其他重复字段未提供 | 服务端核验后归一化并创建任务；不强制客户端重复提交字段 | 1.6 2.1 | E1/E2a |
| A-37 | 显式 Take 不存在不降级 | Session/Video 有效，metadata 中的显式 Take 或 Modular 权威绑定中的 Take 不存在 | HTTP 404 `recording_source_not_found`；没有 session-only Job，Modular 在进入计划校验前返回来源错误 | 1.6 2.2 2.3 | E1/E2a |
| A-38 | 任务摘要投影三态 | 读取已核实录制、明确 Upload、来源不可证旧 Job | 分别返回 `verified_recording`/`upload`/`unknown`；`sourceAssetRef` 与服务端归属一致，非录制状态的 `recordingSessionId` 为空；内部字段不可见 | 6.6 6.7 | E1/E2a |
| A-39 | A/B Session 过滤均排除冲突 Job | 历史 Job 无合法快照，顶层 Session=A，metadata Session=B；分别查 A 与 B 的列表 | 两者都排除该 Job；真正同源者仍返回。读后原 payload 无变化 | 6.5 6.6 6.7 | E2a |
| A-40 | 前端素材入口统一使用公共归属投影 | Recording 卡片及工作区加载同源、异源、冲突 Job，其中包含活动任务及结果 | 列表和直达工作区与后端过滤一致；素材卡、历史、活动、结果、报告只认领投影与当前素材匹配的 Job | 6.3 6.5 6.7 | E1/E2a/E2b |
| A-41 | 上传素材按 Video Registry 归属 | 上传素材候选含明确 Upload、已核实录制和无证明的旧 Job | 仅 `sourceStatus=upload` 且 `sourceAssetRef` 匹配当前 Video 的 Job 出现在上传历史和活动任务中 | 6.5 6.6 6.7 | E1/E2a |
| A-42 | Take 路径缺失时使用 Session 路径 | Take 没有持久化路径值，所属 Session 有可用服务端路径 | 只读解析器使用 Session 路径；不读取 HTTP `metadata.session_dir` | 1.5 | E1/E2a |
| A-43 | 服务端 Job 位置创建时落盘 | Take/Session 均无位置，新的 Job 有受控存储 ID 与相对键 | Job 创建时 `trustedArtifactLocation` 与 Job、已核验来源一并持久化；状态更新后可重读并定位 | 1.4 1.5 | E2a |
| A-44 | 已登记外接卷离线不回退 | 首个已登记位置的卷离线，挂载点目录仍存在或较低层位置有效 | 返回 `location_unavailable`；不使用低优先级或本地目录 | 1.5 | E1/E2a |
| A-45 | 缺失所有可信位置 | Take、Session 和 Job 均无合法可用位置 | 返回 `location_unavailable`，不以请求字段推导路径 | 1.5 | E1 |
| A-46 | 客户端路径不能成为可信位置 | HTTP metadata 指向其他绝对目录，创建并重新读取 Job | 实际打开、写入、读取位置不受影响；持久化 `trustedArtifactLocation` 来自服务端，不能从原 metadata 回退 | 1.5 4.4 | E2a |
| A-47 | Worker 重启恢复可信位置 | 临时 SQLite/存储根创建 Job 后重启 Worker，删除进程内上下文 | Worker 仅凭持久化的 Take、Session 或内部 Job 位置恢复产物定位；离线仍返回 `location_unavailable` | 1.4 1.5 4.2 | E2a |
| A-48 | 历史 Job 产物仍按旧路径读取 | 读取具有既有 ArtifactRef/产物根的历史 Job | 原有 Job ID 与受控历史读取路径继续可读；不把历史 metadata.session_dir 升格为可信根 | 1.5 | E1/E2a |
| A-49 | 第二视角变化时双摄 Parent 不复用 | 同 Take、相同参考机位和同计划/签名候选，但完整绑定的第二路登记 Video 不同 | 创建独立 Parent；仅参考机位或计算身份相同不足以复用 | 5.2 5.4 3.2 3.7 3.8 | E1/E2a |
| A-50 | 同字节异 Video 的 Modular Upload | 登记 Video A/B，内容及 `plan_hash` 相同、Registry ID 不同。仅有 A 的 Job 时分别用 B 创建、请求新版本，并对 B 的同 ID 请求重试 | 既不复用 A，也不关联 A 的 `previousJobId`。同 B 的请求仍可合法复用/串前序；A/B 素材历史按 ID 隔离；计算节点只按既有缓存合同共享 | 3.5 3.7 3.8 6.5 6.7 | E2a |
| A-51 | 双引擎内部载荷往返 | 分别以 Legacy/Modular 创建录制 Job，在 SQLite 检查 `payload_json`，再经 `get/list/update/save` 与 `_persist_payload` 往返 | 同一内部记录的快照和位置均保留；持久化属性不依赖公共 Summary。无新字段的旧记录仍可读 | 1.4 1.5 3.7 | E1/E2a |
| A-52 | Worker 生命周期不丢可信记录 | 认领后经历 running、成功、失败、取消和 interrupted/重启恢复分支，分别重新读取 SQLite | 更新进度与终态不清掉或改写 `recordingSourceSnapshot`、`trustedArtifactLocation`；重启从同一持久化记录恢复位置 | 1.4 1.5 | E1/E2a |
| A-53 | 公开响应不泄露内部记录 | 对同一 Job 走创建、列表、详情/轮询、进度、取消、Modular resume、结果回退/运行清单及报告中的所有摘要入口，并检查公开 OpenAPI | 返回允许字段和服务端安全投影，递归检查整体响应不含内部快照、位置及绝对路径；未增加客户端可设置的信任字段 | 6.6 6.7 | E2a |
| A-54 | 客户端伪造来源状态和内部记录 | 顶层及 metadata 传伪造的业务快照、可信位置、`sourceStatus`、`sourceAssetRef`，并请求认领未核实录制 | 伪造字段被拒绝或忽略；归属和位置完全取自登记及服务端。错误详情也无内部信息 | 2.2 4.1 4.4 6.6 6.7 | E1/E2a |
| A-55 | 冲突 Job 仍能按自身 ID 读取 | 使用 A-39 的 Job，并查询一般任务列表、Job ID 详情及合法结果/报告 | Job 仍可按原权限独立访问，状态为 unknown、归属为空；任何素材入口都不认领它，历史 payload 无变化 | 6.3 6.5 6.6 6.7 | E1/E2a/E2b |
| A-56 | 合法 session-only 录制定位 | Take 搜索成功且返回零个，Session↔Video 核验成功，Session 有可信位置 | 创建成功并使用 Session 登记位置，保留 session-only 关系；与 Take 路径未配置情形 A-42 均有覆盖 | 1.3 1.5 2.1 | E2a |
| A-57 | 无效位置和历史路径受控 | 首个登记位置无效、越界、原根变更、同路径替换卷或与 Job/来源不匹配；另用旧 payload 植入裸 metadata 路径 | 无效位置拒绝并返回 `location_unavailable`，不回退。有受控历史证据者仍能访问原产物，裸历史路径不能升级为可信位置 | 1.4 1.5 | E1/E2a |
| A-58 | 回滚前既有产物保持可读 | 取临时库中的旧 Job/受控历史产物并创建新 Job，切回旧 Reader/对应发行版读取测试夹具，并核对切换期间新版 Job 的读路径 | 旧 Reader 仍能读取旧 Job 的受控产物。若新版任务只可通过新定位读取，保留兼容 Reader 并排空 Worker；隔离旧取消、重试、重存和维护进程，核对新版记录字段没有被旧写入抹掉，直至已有访问可由旧版本证明兼容；不得删除或迁移旧产物 | 1.4 1.5 | E2a |
| A-59 | Modular 单摄不进入双路同步校验 | 合法单摄请求无 `source_binding` 且登记为单路；另测带权威双摄绑定及 D-07 内部入口 | 单摄复用既有登记归属检验，通过时无需双路 provenance；双摄继续核验权威绑定；内部入口凭登记上下文并保持停录门控 | 2.1 4.1 4.2 5.2 | E1/E2a |
| A-60 | 规范 slot 后才计算指纹 | 同一 Video 一侧省略 slot、一侧显式，登记唯一指向某机位；对照组无法唯一核实或显式互相冲突 | 唯一场景先归一为同一业务身份并得到相同 fingerprint；不以原始机位字段哈希否决合法等价；无唯一证明时保留未指定、不得与已指定机位假装一致 | 3.5 3.6 5.1 | E1 |
| A-61 | 三种可复用状态并存的稳定选择 | 候选覆盖全部六种状态，`queued`/`running`/`succeeded` 同源且等价，含并列创建时间。扰动更新时间/枚举顺序，重启后再次提交 | 排除 failed/canceled/interrupted。按 `(createdAt DESC, id DESC)` 选首条，状态无排序权重，更新时间和枚举顺序不影响结果 | 3.1 3.2 3.3 | E1/E2a |
| A-62 | E2a 隔离 API 往返证据 | 通过 FastAPI/TestClient 或等价测试入口，用临时 SQLite、存储根和合成数据执行 E2a | 记录路由请求与响应、数据库与定位结果，覆盖创建→持久化→重读、来源核验、Legacy/Modular 复用和前端 API 契约；组件单测证据归 E1 | 7.1 6.7 | E2a |
| A-63 | 无 Video ID 的既有 CLI 分析 | 对未登记的合法媒体按 CLI 原入口提交同计划及新版本请求 | 可生成独立 Job；未证明 Video 业务身份前没有 Job 复用、版本串联或 Library 素材归属。节点缓存仍按计算合同判定 | 3.7 3.8 6.5 | E1/E2a |
| A-64 | 历史登记暂不可访问 | 旧 Job 有一致声明但没有有效业务快照，登记查询不可达 | 历史来源 unknown，不参加复用或素材认领；已授权的 Job ID 读取仍可，旧载荷无写入。新请求登记不可达走 A-08 | 3.5 3.6 6.3 6.7 | E1/E2a |
| A-65 | 完整枚举与签名算法边界 | 设置大量候选，异源/不可复用者位于前段；对照只切换内部快照和切换参与旧算法的规范化 metadata | 完整枚举找到后续合法候选。增内部快照不改变同一计算/签名输入，规范化 metadata 可能产生不同的新 Legacy 签名；旧签名保持原值 | 1.4 3.1 3.2 3.4 3.7 | E1 |
| A-66 | 已有签名和计算合同回归 | 分别改变有效配置、名册/回合、模块未消费的上下文字段 | Legacy 仍区分现有签名规定的配置和 roster/context 改动；Modular 未消费字段维持计算计划与节点缓存语义，复用仍须业务身份等价 | 3.2 3.4 3.7 3.8 | E1 |
| A-67 | Modular 事务一致性 | 对同计划同源和异源并发提交，另对写入环节注入失败 | 同源复用和异源分离受既有事务保护；不留下半写的内部记录或跨来源前序，下一次重试按持久化记录判定 | 3.7 3.8 | E2a |
| A-68 | Legacy 显式新版本关系 | 同输入/配置签名存在较新的异源、不可复用状态旧任务，以及合格同源候选；随后只保留异源候选复测 | 始终新建；选择排序首位的合格同源前序并递增版本；无合格前序时省略 previousJobId 并从版本 1 开始 | 3.1 3.2 3.3 3.4 7.1 | E1/E2a |

## 级别与执行环境

- **E1**：源码、类型、纯函数、单元、组件、序列化和 Mock 回归。
- **E2a**：隔离环境的真实 API 与契约集成。通过 FastAPI/TestClient 或等价入口，使用临时 SQLite 和存储根，验证创建、持久化、重读、来源验证、两种引擎复用及前端 API 请求与响应。
- **E2b**：Apply 后由 QA Agent 在隔离本地浏览器使用真实前后端服务、临时 SQLite、临时存储根和合成夹具执行，由负责人审阅证据。
- **E3**：真实录制短窗口，须另行获授权。

## 覆盖说明

- **T1 Legacy 枚举**：A-11、A-12、A-13、A-15。异源首条遮挡（A-11）与稳定顺序（A-13）是本次最关键的回归。
- **T2 Take 唯一性**：A-08（异常 ≠ 零个）、A-09（零个才可 session-only）、A-10（唯一补齐）、A-14（多个拒绝）。
- **T3 camera_slot**：A-16（省略合法）、A-17（默认视图不是来源身份）、A-18（双摄绑定回归）。
- **T4 内部可信入口**：A-20、A-21、A-22、A-23。
- **Q1 兼容**：A-19。
- **Q2 保守新建**：A-12（允许新建）、A-04~A-08（拒绝创建）两组必须能同时通过，才说明边界没被混淆。
- **Q3 E2b**：A-24。
- **素材工作区**：A-25（独立复审补入）。
- **Modular Job 身份与计算缓存分离**：A-27～A-31。
- **历史来源解析与等价**：A-32～A-34。
- **请求来源冲突与显式 Take**：A-35～A-37。
- **来源状态投影与素材归属**：A-38～A-41。
- **可信产物定位与历史兼容**：A-42～A-48。
- **双摄 Parent 完整来源身份**：A-49。
- **C1 内部记录与公共投影**：A-01、A-02、A-27、A-32、A-38、A-51～A-54、A-67。
- **C2 统一素材归属**：A-25、A-33、A-38～A-41、A-55、A-64。
- **C3 Upload Video 身份**：A-03、A-31、A-41、A-50、A-63、A-65。
- **C4 可信产物位置**：A-08、A-26、A-42～A-48、A-51、A-52、A-56～A-58。
- **W1 / W2 / W3 / W4**：分别见 A-59、A-16/A-34/A-60、A-11/A-13/A-61/A-65、A-19/A-24/A-62。

- **任务覆盖**：35 项任务均有显式场景引用。7.1 由 A-62 追溯，实际执行范围覆盖矩阵中全部 E1/E2a 场景。

## 不作为通过证据的项

- 前端 53 项、后端 93 项是修复前基线，只说明既有行为现状。
- OpenSpec `--strict` 通过只证明提案结构有效，不证明代码已实现或行为已验证。
