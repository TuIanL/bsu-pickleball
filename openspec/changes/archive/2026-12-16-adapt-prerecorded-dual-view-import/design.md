# Design

## Context

动机见 proposal.md。这里只列影响方案的现状与约束。

- **来源模型**：CaptureTake 的 `source_session_type` 目前只有 `recording` 和 `sync_recording`，都由录制流程创建；表上已有唯一约束 `uq_take_source(source_session_type, source_session_id)`。正式库里该列是 VARCHAR(14)，没有 CHECK 约束。
- **双摄来源读取**：双摄向导（`MultiViewAnalysisSetupPage`）和同步工作台（`SyncCalibrationWorkbenchPage`）都通过 `getSyncRecording(take.source_session_id)` 拿两路 `registered_video_ids`、`camera_slots`、时长、帧率和比赛形式。比赛库的双摄卡片来自同步录制会话 JSON（`listSyncRecordings`），不是 DB 里的 Take。
- **下游文件约定**：PTS sidecar 固定为 `<媒体路径>.pts.jsonl`，并校验它与登记媒体的位置绑定；poster 写在媒体旁；joint 执行器不允许 nominal FPS 回退，因此每路必须有 sidecar；Debug Replay 前的 CaptureTrack 修复要求登记媒体位于 Take 目录内；`SyncAnchorAssetService` 和 CaptureTrack 修复都从 Take 目录的 `metadata/recording_session.json` 或 `manifest.json` 读两路登记与相机标识。
- **同步门控**：joint 模式创建分析时已经要求人工锚点确认（`require_manual=true`）。但状态接口默认按 `require_manual=false` 计算，对没有 calibration 的双摄 Take 会返回 `analysis_allowed=true`，向导会先显示“同步就绪”，到创建时才失败。`_ensure_sync_calibration` 只对 `sync_recording` 从录制分段时间推导降级同步。
- **分析归属校验**：模块化运行时在有 `capture_take_id` 时按 Take 的登记信息校验来源，并要求 `recording_session_id` 为空或等于 Take 的 `source_session_id`；没有 `capture_take_id` 时才回退去查录制会话。
- **运行环境**：网站跑在用户 Mac 上（uvicorn --reload）。双机位素材在 exFAT 外接盘 Elements（约 776 GiB 可用），内置盘约 13 GiB 可用。已有原生目录选择器 `/api/storage/pick`（osascript / PowerShell / zenity）和 Take 目录规划 `create_capture_storage_plan`。

## Goals / Non-Goals

**Goals:**

- 导入只负责把两路文件变成一个合格的双摄 Take；之后的同步、标定、分析与录制素材走同一条代码路径。
- 原始素材零写入；导入失败不留下任何业务记录。

**Non-Goals:**

- 自动同步（音频互相关、画面事件对齐）。
- 转码、裁剪、多段拼接、批量导入多场。
- 导入到已有场次、导入单路视频（单路仍走「上传视频」）、导入素材的 A/B 单机位分析入口。
- 浏览器远程上传（导入依赖后端直接读本机文件）。
- 调整同步质量门槛，包括覆盖率算法。
- 把录制素材的双摄来源读取也迁到新接口。

## Decisions

### D1 来源类型 `prerecorded` 和内容导入键

- `SourceSessionType` 增加 `prerecorded`（11 个字符，放得进现有 VARCHAR(14)，不需要 DDL）。`source_session_id` 存导入键（64 位十六进制）。现有唯一约束天然给出数据库级幂等：两个任务同时登记同一导入键时，后提交的事务冲突回滚，返回已有 Take。
- 内容指纹 v1 = SHA-256（文件大小 ‖ 前 8 MiB ‖ 后 8 MiB），文件小于 16 MiB 时对全文计算。导入键 = SHA-256（`prerecorded.v1|` ‖ cam_1 指纹 ‖ `|` ‖ cam_2 指纹）。机位顺序进入导入键，所以 A/B 对调是另一个导入（对应 Notion 验收「相同 SHA 不同 slot 保留」）；预检提醒并要求用户明确确认。
- 完整 SHA-256 在复制时顺带算出，写进来源记录做审计。预检不用它，因为在外接盘上对 1.2 GB 文件做整文件哈希要十几秒。登记时若发现导入键相同但完整 SHA-256 不同，拒绝并提示。
- 进行中的任务用应用层任务表按导入键去重，再加数据库唯一约束兜底。
- 备选：整文件 SHA 做键（预检太慢）；路径加 mtime 做键（换个目录或改名就会重复导入）。都不采用。

### D2 复制到受管 Take 目录，不原地引用

- 副本放在 `<保存位置>/captures/<日期>/<take_id>/media/`，复用 `create_capture_storage_plan`，与录制 Take 的目录结构一致；sidecar、poster、同步锚点、场景标定都写在 Take 目录内。
- 理由：上面列出的下游约定都假设“媒体在 Take 目录里、旁边可以写”。原地引用要么在原始素材旁写 sidecar 和 poster（违反只读），要么把它们的位置改成可重定向，牵涉登记、timing 接口、同步工作台、绑定校验、joint 执行器、CaptureTrack 修复、启动扫描等约 8 到 10 处，回归面大。
- 代价：每场多占约 2.4 GB、多花几分钟。用预检的空间检查、保存位置选择和进度显示来缓解。
- 备选：硬链接（exFAT 不支持，而且和原文件共享 inode）；APFS clonefile（源和目标在同一 APFS 卷时可以零成本复制，可作后续优化，本期不依赖）。

### D3 导入任务模型

- 单 worker 后台执行器，同一时间只跑一个导入，避免两个大文件同时读写同一块外接盘。任务状态以 JSON 原子写在 `data/prerecorded-imports/jobs/`。阶段：`probing → copying_cam_1 → copying_cam_2 → extracting_timing → registering → completed`，以及 `failed`、`canceled`、`interrupted`。
- 复制：按 1 MiB 分块读源文件，写 `*.part`，同时更新进度和哈希，检查取消标志；写完 fsync、校验大小，再原子改名。
- 任务开始时创建 Take 目录并写入标记文件 `.prerecorded-import.json`（job_id、导入键）。清理只删除带本任务标记、且位于所选保存位置 `captures/` 下的目录。
- 后端启动时把 `running` 任务标为 `interrupted`，按上一条规则清理。开发期间 uvicorn --reload 也会走这条路径。
- 备选：复用分析任务编排（语义和生命周期都不同）；不持久化任务状态（重启后用户看不到结果）。都不采用。

### D4 登记顺序与原子性

1. 两路复制完成。
2. 对副本物化 PTS sidecar（现有 `materialize_registered_video_timing`），失败即导入失败。
3. 写 `metadata/import_source.json` 和 `manifest.json`。
4. 登记两路 registered video（id 前缀 `imp-`，来源 `prerecorded_import`）。
5. 在一个数据库事务里创建 FieldSession、CaptureTake、两个 CaptureTrack，并初始化 Take 时间线。
6. 异步生成 poster，失败不阻断（沿用现有 poster 规则）。

第 5 步失败时删除第 4 步的视频登记，再按 D3 清理目录；若是唯一约束冲突，返回已有 Take。

- Take 时间：`started_at` 取用户填写的比赛日期时间，默认取 cam_1 容器里的 `creation_time`，没有就取文件修改时间；时长取 cam_1（参考机位）。
- `camera_id` 默认 `imported-a` / `imported-b`，与槽位分开保存；用户可填写机位名称作为展示标签。本期不关联真实设备 ID。

### D5 Take 目录清单

- `manifest.json`：沿用 `capture_manifest.v1` 的字段，再加 `source_session_type: "prerecorded"`、`import_key`、`registered_video_ids`、`camera_slots`、`display_title`、`display_date`。现有解析在没有 `recording_session.json` 时会读 `manifest.json`，不需要改解析代码。
- `metadata/import_source.json`（`prerecorded_import_source.v1`）：每路原始绝对路径、文件名、大小、mtime、内容指纹、完整 SHA-256、ffprobe 摘要；以及导入时间、job_id、导入键。
- 不写 `metadata/recording_session.json`，也不写录制分段或时钟数据。

### D6 同步门控

- `SyncAnchorAssetService.status`：Take 来源为 `prerecorded` 且没有有效的人工确认时，不论 `require_manual` 参数，都返回 `required`（有草稿时为 `draft`）、`analysis_allowed=false`、原因码 `prerecorded_manual_sync_required`。已确认时沿用现有质量与 provenance 判定。这样向导不会先显示“同步就绪”再在创建时失败。
- `_ensure_sync_calibration` 对非 `sync_recording` 的 Take 本来就不推导，保持不变，补测试锁定。
- 已知限制：覆盖率 = 锚点在参考机位上的跨度 ÷ 参考视频时长，需要至少 50%。两路起止时间相差很大时可能达不到。本期不改门槛，在验收中记录；需要时另开变更评估“按两路重叠区间计算”。

### D7 双摄来源读取

- 新增 `GET /api/prerecorded-imports/{take_id}`，返回向导和工作台需要的字段：`registered_video_ids`、`camera_slots`、`duration_sec`、`fps`、`match_format`、`court_name`、`started_at`、标题和来源记录。
- 向导和工作台按 `take.source_session_type` 分派：`prerecorded` 读这个接口，其它来源继续走 `getSyncRecording`。录制素材的请求路径不变，回归面最小。
- multiview 任务 metadata：`capture_take_id` 为 take_id，`recording_session_id` 为导入键（等于 Take 的 `source_session_id`，满足模块化运行时的归属校验）。
- 备选：做一个所有来源通用的 Take 双摄来源接口，并把录制素材也迁过去。更整洁，但要动现有的稳定路径，留到以后。

### D8 比赛库与场次

- LibraryItem 新增 kind `prerecorded`（sourceId 为 take_id），数据来自 `GET /api/prerecorded-imports`（DB 里的 prerecorded Take 加上 Take 清单）。凡是按 `kind === "sync_recording"` 判断的双摄展示逻辑，改为判断“是否双摄 kind”，避免复制粘贴两套。
- 每次导入新建一个 FieldSession（dual、completed，标题等取自表单）。FieldSession 列表返回派生字段 `origin`；采集首页隐藏导入场次；FieldSession 删除接口对含导入素材的场次返回 409，避免留下孤儿 Take。
- 标题和日期编辑写 Take 清单里的 `display_title` / `display_date`（`PATCH /api/prerecorded-imports/{take_id}`），与比赛库“每个素材独立真源”的规则一致。

### D9 删除

- `DELETE /api/prerecorded-imports/{take_id}`：先做现有的分析引用检查（模块分析证据的 retention 引用、pending/processing 的分析任务），有引用返回 409。然后删除 Track 及子记录和 Take 行（Take 行也删，这样同一对文件以后还能再导入）、两条视频登记、Take 目录（路径必须在 Take 的保存位置 `captures/` 下），最后删除已经没有 Take 的导入场次。
- 原始文件路径只出现在来源记录里，删除代码不会把它当作删除目标。
- 备选：只做软删除或归档。唯一约束会挡住再次导入，副本也继续占空间，不采用。

### D10 原生文件选择

- Mac：`osascript` 的 `choose file`（限定 `public.movie` 类型）；Windows：PowerShell OpenFileDialog；Linux：zenity 或 kdialog 的文件选择。超时和取消行为与现有目录选择器一致。粘贴绝对路径作为兜底。

## Risks / Trade-offs

- [磁盘占用翻倍] → 预检强制检查空间；保存位置默认沿用上次导入的位置；页面显示所需空间。后续可做同卷 APFS clone。
- [导入耗时：复制约 2.4 GB，加上解码提取 PTS，一场要几分钟] → 后台任务、分阶段进度、可以离开页面、可以取消。
- [HEVC/MOV 等非 H.264 素材在浏览器或分析中表现不确定] → 预检提醒，不转码；验收时用手机 MOV 样本跑一次预检。
- [两路起止相差大，人工锚点覆盖率达不到 50%] → 本期不改门槛，记录在验收里（见 D6）。
- [回滚到不认识 `prerecorded` 的旧代码时，读取这些 Take 会报枚举错误] → 回滚时保留枚举值，只隐藏入口；如果必须移除，先经负责人同意再删除导入记录。
- [内容指纹碰撞] → 大小加首尾 16 MiB 对视频文件几乎不可能碰撞；登记时再用完整 SHA-256 核对（见 D1）。
- [开发期间 uvicorn --reload 打断正式网站上的导入] → 有启动恢复；实施和测试一律用独立端口和独立数据目录。
- [外接盘中途拔出] → 任务失败并清理，原始文件无损；已导入素材所在的盘不在时，沿用现有“媒体不可用”的表现。

## Migration Plan

- 无 DDL，无数据迁移。PR 合并后重启正式网站即生效；已有 Take、会话 JSON 和分析结果都不变。
- 回滚：隐藏入口并停用导入 API，保留 `prerecorded` 枚举值，使已导入的数据仍可读。删除已导入的记录或副本需要负责人另行同意。

## Open Questions

- 比赛库页是否也要显示进行中的导入（目前只在导入页显示）。可以在验收时按使用感受决定，不影响接口。
- 同卷 APFS clone 的实际收益，实测后再定。
