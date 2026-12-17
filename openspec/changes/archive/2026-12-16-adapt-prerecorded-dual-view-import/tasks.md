# 实施任务

前置：本 Change 经负责人审阅定稿后才开始实施。实施在 `claude/project-thread-ldmn2c` 分支上进行；测试一律使用独立端口（如 8100/5273）和独立数据目录，不停正在运行的网站，不写正式数据库，不改动外接盘上的原始素材。

## 1. 来源类型与登记基础（后端）

- [x] 1.1 在 `SourceSessionType` 增加 `prerecorded`；对正式库只读核对 `capture_takes.source_session_type` 为 VARCHAR(14) 且没有 CHECK 约束，结论写进 PR 说明。补测试证明含 `prerecorded` 的 Take 能写入、读取、按来源查询，且 `recording`/`sync_recording` 的既有测试全部通过。
- [x] 1.2 VideoService 增加导入登记（id 前缀 `imp-`、来源 `prerecorded_import`、媒体留在受管目录、poster 写在副本旁）。测试证明上传视频列表和 uploads 清理命令不会把它当成上传视频或 fixture，视频流、poster、timing 接口对它可用。
- [x] 1.3 实现导入 Take 目录清单写入：`manifest.json`（来源类型、导入键、registered_video_ids、camera_slots、展示字段）和 `metadata/import_source.json`（每路原始路径、大小、mtime、内容指纹、完整 SHA-256、媒体摘要、导入时间），不写 `metadata/recording_session.json`。测试证明 SyncAnchorAssetService 和 CaptureTrack 修复逻辑能从中读出两路登记与相机标识。
- [x] 1.4 实现在一个事务里创建 FieldSession（dual、completed）、CaptureTake（prerecorded、dual、completed，带开始时间与时长）、两个 CaptureTrack（cam_1 primary / cam_2 secondary，video_id、timing_authority=source_pts、sidecar 路径），并初始化 Take 时间线。测试覆盖：唯一约束冲突时整体回滚并返回已有 Take。

## 2. 文件选择与预检（后端）

- [x] 2.1 新增原生文件选择 API（Mac 用 `choose file` 限定视频类型；Windows/Linux 沿用存储目录选择器的同类实现）和路径校验。测试覆盖取消、没有可用选择器、路径不存在、是目录、不可读；在 Mac 上手动确认选择框能弹出并返回路径。（2026-12-12 负责人在测试实例上确认系统文件选择框正常弹出并回填路径）
- [x] 2.2 实现内容指纹（大小加首尾各 8 MiB 的 SHA-256，小于 16 MiB 时对全文）和导入键（按 cam_1、cam_2 顺序）。单元测试覆盖小文件、同内容不同路径得到相同指纹、A/B 对调得到不同导入键。
- [x] 2.3 实现预检 API：ffprobe 媒体摘要；阻断错误（无视频流、时长不可读、A/B 相同、空间不足）；提醒（时长差、规格不一致、非 H.264 或可变帧率、已按相反机位导入、单路已被其它导入使用、选中文件已是系统内录制素材）。用 ffmpeg 生成的小样本测试每一类结果，并断言预检不写数据库、视频登记或目标目录。

## 3. 导入任务（后端）

- [x] 3.1 实现导入任务存储和单 worker 执行器：任务状态 JSON 原子写在数据目录，记录阶段与进度；同一导入键返回已有任务；已有其它任务运行时拒绝新请求。测试覆盖两个相同请求并发时只跑一个任务。
- [x] 3.2 实现复制：写 `.part` 临时文件、边复制边算 SHA-256、校验大小、原子改名、可取消。测试覆盖成功、取消、源文件中途消失、目标写满（模拟），并断言源文件的内容摘要、mtime 和源目录文件列表都不变。
- [x] 3.3 实现帧时间与封面：对副本调用现有 PTS sidecar 物化，失败则导入失败；poster 异步生成，失败不阻断。测试覆盖 PTS 成功和失败两条路径。
- [x] 3.4 串起登记与失败清理：视频登记 → 写清单 → 数据库事务；任何一步失败都撤销已做的登记，并删除本任务的受管目录（只删带本任务标记文件、且位于保存位置 `captures/` 下的目录）。测试在每一步注入失败，断言没有残留的记录、登记或文件。
- [x] 3.5 实现启动恢复：把运行中的任务标为已中断并清理其文件。测试模拟重启后能再次导入同一对文件。
- [x] 3.6 暴露 `/api/prerecorded-imports` 系列 API（选择文件、预检、开始导入、任务状态、取消、列表、详情、修改展示字段），在 API 文档里写明请求与返回。接口测试覆盖重复导入返回已有素材、对调需要确认、进度查询。

## 4. 同步门控（后端）

- [x] 4.1 `SyncAnchorAssetService.status` 对 `prerecorded` Take 在没有有效人工确认时，不论 `require_manual` 为何，都返回 `required` 或 `draft`、`analysis_allowed=false`、原因码 `prerecorded_manual_sync_required`。测试覆盖 `require_manual` 为 true 和 false 两种调用，以及确认后变为 `confirmed`。
- [x] 4.2 补测试锁定：`_ensure_sync_calibration` 不为 `prerecorded` Take 生成 calibration；同步未确认时创建双摄分析被拒绝。录制素材的既有同步测试全部通过。

## 5. 场次与删除（后端）

- [x] 5.1 FieldSession 列表和详情返回派生字段 `origin`；删除接口对含导入素材的场次返回 409。测试覆盖普通场次的列表与删除行为不变。
- [x] 5.2 实现删除导入素材 API：复用现有分析引用检查（有引用返回 409）；删除受管目录（路径必须在该 Take 的受管目录内）、两条视频登记、Track 及子记录、Take 行，以及已经没有 Take 的导入场次。测试断言源文件不变、删除后可以重新导入、越界路径被跳过并记录告警。

## 6. 导入页与比赛库（前端）

- [x] 6.1 新增导入页：A/B 文件选择与交换、比赛信息、保存位置与可用空间、预检结果、对调确认、进度与取消、完成后去同步或打开素材；重新进入页面能看到进行中的任务。比赛库页头加「导入双机位视频」入口。vitest 覆盖预检阻断、提醒、重复导入跳到已有素材、进度、失败后重试。
- [x] 6.2 LibraryItem 增加 `prerecorded` kind：adapter、路由 `/library/prerecorded/{takeId}`、导航类型、卡片「导入」标识、来源筛选、双摄封面、按 `capture_take_id` 选 primary 分析、标题和日期写导入素材自身字段、删除入口；把按 `sync_recording` 判断的双摄展示逻辑改为判断“是否双摄 kind”。vitest 覆盖投影、筛选、CTA 路径、标题编辑和删除。
- [x] 6.3 素材详情页对导入素材显示两路预览、导入来源（原文件名与路径、导入时间）和分析历史，不显示合并入口和 A/B 单摄入口。vitest 覆盖。
- [x] 6.4 采集首页按 `origin` 隐藏导入场次。vitest 覆盖。

## 7. 双摄向导与同步工作台接入（前端）

- [x] 7.1 双摄向导按 Take 来源加载两路信息：`prerecorded` 读导入详情接口，其它来源继续读同步录制会话；创建任务时 metadata 带 `capture_take_id`。vitest 覆盖两种来源，并断言录制素材的请求不变。
- [x] 7.2 同步锚点工作台按同样方式加载导入素材，timing 修复入口可用。vitest 覆盖。

## 8. 集成验收

- [x] 8.1 跑后端相关测试与前端 typecheck、lint、vitest 全量，记录结果；有失败先修复再继续。
- [x] 8.2 在 Mac 上用独立端口和独立数据目录启动测试实例，以外接盘 2026-07-12 的约 31 秒双机位测试素材为只读来源，完成真实端到端：选文件 → 预检 → 导入 → 比赛库卡片 → 同步工作台人工确认 → 双摄分析（短片段）→ 查看结果。导入前后对源文件做 SHA-256 与 mtime 比对，结果写进验收记录。
- [x] 8.3 在测试实例验证：重复导入返回已有素材、对调需要确认、取消和失败后可以重试、删除后源文件不变且可以重新导入；对一段手机 MOV 素材只跑预检，记录编码提醒是否正确。
- [x] 8.4 回归：在测试实例确认已有同步录制素材的比赛库卡片、双摄向导和同步工作台行为不变；整理验收记录，链接到 Notion PB-034。（测试实例里没有同步录制素材，且不把测试构建指向真实数据，合并前由前端 841 项与后端同步/双摄/场次测试回归覆盖；2026-12-16 合并后在正式网站只读抽查 `sync_20260720_124214_01b591`，比赛库卡片、详情页、双摄向导和同步工作台均正常，见 verification.md）

## Workflow follow-up

- PR 合并需要负责人审批；合并后重启正式网站即生效，不需要数据迁移。
- 负责人验收通过后再 Archive，并同步主规格。
