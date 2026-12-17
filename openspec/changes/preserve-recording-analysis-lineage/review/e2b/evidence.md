# E2b 证据与结论（负责人已签署）

**结论草案：31 项检查全部通过，A-01、A-40、A-55 在真实前后端和隔离浏览器里的表现符合验收矩阵。** 过程中发现一个与本变更无关的既有前端问题（四角标定帧不加载），已记录并另行修复。

## 执行记录

| 项 | 取值 |
|---|---|
| 执行时间 | 2026-12-15 00:58（太平洋时间） |
| 执行者 | Claude（QA 角色），按 `runbook.md` |
| 代码 | 分支 `claude/project-thread-dwgg8p`，本证据随附提交 |
| 环境 | 临时根 `/private/tmp/pb031-e2b.*`；临时 SQLite（`data/app.sqlite3`、`data/analysis_control.sqlite3`）；临时存储根；ffmpeg 合成的 4 秒 640×360 视频；外部 worker 模式无消费者 |
| 服务 | uvicorn 与 Vite 各占一个随机高位端口，浏览器经 Vite 代理访问后端 |
| 浏览器 | Chrome for Testing headless shell 156.0.8078.4（Playwright 1.52），视口 1280×900 |
| 隔离 | 未访问 `backend/data`、外接盘或摄像机；正式网站端口未占用；结束后 `stop.sh` 已停掉两个进程 |

## 结果

| 验收项 | 检查数 | 通过 | 主要证据 |
|---|---:|---:|---|
| A-01 Legacy Full 创建并归属录制 | 10 | 10 | `api/a01-create.json`、`api/after-new-job.json`、`db/after.json`、`screens/A-01-*` |
| A-40 前端素材入口统一使用公共归属投影 | 12 | 12 | `api/before-list-session-*.json`、`browser.har`、`screens/A-40-*` |
| A-55 冲突 Job 仍能按自身 ID 读取 | 8 | 8 | `api/before-job-conflict*.json`、`db/before.json` 与 `after.json`、`screens/A-55-*` |
| A-24 E2b 隔离执行 | 1 | 1 | 本文“执行记录”、`runbook.md` |
| **合计** | **31** | **31** | `summary.json` |

### A-01

从 Session A 的录制工作区点“开始分析”，进入 `/analysis/new?videoId=video-a&source=recording&sessionId=session-a…`，完成四角标定后点“确认并启动分析”。

- 浏览器发出的创建请求带 `videoId=video-a` 与 `recording_session_id=session-a`，没有带 Take。
- 响应 200，新任务 `job-f00ff5e66b` 排队，公开投影为 `sourceStatus=verified_recording`、`sourceAssetRef={kind: recording, sourceId: session-a}`、`previousJobId=null`。响应里没有 `recordingSourceSnapshot`、`trustedArtifactLocation` 或本机路径。
- 控制库里该任务的内部记录：

| 字段 | 值 |
|---|---|
| `recordingSourceSnapshot` | `kind=recording`、`sessionType=recording`、`sessionId=session-a`、`videoId=video-a`、`captureTakeId=take-a`（服务端补齐唯一 Take）、`provenance=verified_declared`、`declaredBy=web` |
| `trustedArtifactLocation` | `storageId=take:take-a`、`relativeKey=analysis/job-f00ff5e66b`、`jobId` 与来源指纹一致、`volumeId=system` |
| `metadata` | `recording_session_id=session-a`、`capture_take_id=take-a` |

- 创建后 A 工作区历史从 1 条进行中变为 2 条，B 工作区不变；控制库只多了这一条任务。

### A-40

- 后端过滤：`recording_session_id=session-a` 只返回 `job-done-a`、`job-active-a`；`session-b` 只返回 `job-done-b`，不含 metadata 写着 Session B 的 `job-conflict`。
- 比赛库卡片：A 显示“2 次分析”与排队中的活动任务；B 只显示“分析完成”。
- 工作区历史：A 为 1 条已完成加 1 条进行中；B 为 1 条已完成；两处都没有冲突任务的标题或报告号。B 工作区点“查看结果”打开的是 `job-done-b`。
- 伪造直达链接：在 A 工作区带 `analysisJob=job-done-b`、在 B 工作区带 `analysisJob=job-conflict`，页面都提示“所选任务不存在或无法确认属于此素材，仅显示本素材的分析”，并从地址栏去掉该参数。
- 浏览与直达访问前后，四条已有任务的 `payload_json` 哈希全部不变。

### A-55

- `GET /api/analysis/jobs/job-conflict` 返回 200，`sourceStatus=unknown`、`sourceAssetRef=null`；结果与报告接口均返回 200；一般任务列表包含它。
- 任务管理页里它显示“来源未知”，没有“返回录制”入口；同页的 `job-done-a` 显示“来源录制”并可返回录制。
- 按 ID 打开详情页显示“分析完成”；报告页与同素材正常任务 `job-done-a` 的显示完全相同，没有被归属检查拦下。
- 读取前后 `payload_json` 的 SHA-256 相同（`fd0f8c52…`），历史载荷没有被改写。

## 发现

1. **四角标定帧不加载（既有问题，非本变更引入）**。从录制发起分析时，标定区一直显示“正在读取可标定画面”，“确认并启动分析”按钮不出现。原因：React 先在页面外构建标定组件，视频在挂进页面前约 260 毫秒就读完了元数据，`onLoadedMetadata` 触发时元素引用还是空的，没有跳到标定帧，之后也不会再触发。本变更没有改动标定组件（`CourtCornerCalibrator.tsx` 与 main 相同），问题出在组件自身的时序。页面上的“后一秒”可以恢复，取证时按这个操作继续，见 `screens/A-01-0-calibration-frame-stuck.jpg` 与 `summary.json`。修复另走单独分支。
2. **停止脚本误判进程身份（已修复）**。`start.sh` 由 Python 调用 `ps`，Python 会把子进程的 `LC_CTYPE` 强制成 UTF-8；`stop.sh` 在 shell 的 C 区域设置下调用 `ps`，中文路径被转义，哈希对不上，于是拒绝停止。两边现在都固定 `LC_ALL=C`，本次结束时 `stop.sh` 已正常停掉两个进程。
3. **控制台 6 条 404**。都是合成任务的 `visualization-data`，正常任务与冲突任务表现一致，属预期。

## 负责人签署（7.3）

- [x] 已审阅以上证据，E2b 通过
- [ ] 不通过，原因：

签署人：TuIan　　　　日期：2026-12-17

签署说明：以上浏览器证据对应提交 `a3e6c0e`。之后合入的 PR 9（预录双机位导入）整合与 Codex 修复（`5528bce`、`b50814f` 等，至 `eab9fab`）未重跑 E2b，由单元/集成测试覆盖，且该提交 CI 全绿（[run 49729272186](https://github.com/TuIanL/bsu-pickleball/actions/runs/49729272186)）。负责人决定不重跑 E2b，直接签署。

E3（真实录制短窗口）不在本次范围，需另行授权。
