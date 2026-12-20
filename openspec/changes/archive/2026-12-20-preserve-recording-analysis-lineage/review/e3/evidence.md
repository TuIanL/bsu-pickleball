# E3 真实录制短窗口验收（2026-12-20）

**结论：通过，过程中发现并修复 1 处历史兼容问题（PR 17）。** 负责人 2026-12-18 授权在真实数据上执行 E3。验收在正式网站上进行，使用真实数据库和外接盘上 7 月 20 日的三条双摄录制。

## 范围与环境

- 正式网站：`pre-pickleball` 主目录，先后运行 main `2b0fe85`（PB-031 已合并）和 `b9e91ec`（再加 PR 16、PR 17）。
- 数据：真实 `backend/data/` 数据库，外接盘 Elements 上的原始录制。执行前已把两个数据库备份到 `.runtime/backups/20261218-before-e3-sync/`。
- 短窗口任务：7 月 20 日 12:13 录制（`sync_20260720_121319_e7f03b` / `ct_9997fa5aedf7`）的 0–120 秒双摄联合分析 `job-c8f7d6c2f7`。它同时是 PB-015 的开场同步重跑，见 [重跑记录](../../../../restore-confirmed-four-player-joint-analysis/rerun-0-120-2026-12-20-sync-r1.md)。
- 接口原文在 `api/`，截图在 `screens/`。

## 检查项

| # | 检查 | 结果 | 证据 |
|---|---|---|---|
| E3-1 | 从录制发起的双摄任务带来源快照 | 通过。`kind=recording`、`sessionType=sync_recording`、`sessionId=sync_20260720_121319_e7f03b`、`captureTakeId=ct_9997fa5aedf7`，`viewBindings` 为 cam_1/174/rec-db6e9e990a 与 cam_2/175/rec-8c69adad75，`provenance=verified_declared` | 数据库 `analysis_jobs.payload_json#$.recordingSourceSnapshot` |
| E3-2 | 公开接口的来源状态 | 通过。`sourceStatus=verified_recording`，`sourceAssetRef={sync_recording, sync_20260720_121319_e7f03b}` | `api/public-job-c8f7d6c2f7.json` |
| E3-3 | 录制页只列自己的任务 | 通过。12:13 录制页列出 7 个任务（新任务、中断任务和 5 个旧任务），每个都指向这条录制，没有别的录制的任务 | `api/list-session-0720.json`，`screens/E3-0-recording-0720-1213-tasks.jpg` |
| E3-4 | 旧任务按声明重新核验、不写回 | 通过。`job-331787daca`、`job-faf852782a` 核验为 `verified_recording`；执行前后两者的 `payload_json` 完全相同，没有写入快照 | `api/public-job-331787daca.json`、`api/public-job-faf852782a.json` |
| E3-5 | 中断任务仍归属正确 | 通过。`job-cd9b309ee9` 为 `interrupted`，仍列在 12:13 录制页，来源 `verified_recording` | `api/public-job-cd9b309ee9.json` |
| E3-6 | 结果在录制工作区内打开 | 通过。从录制页点“查看结果”进入 `/library/sync_recording/sync_20260720_121319_e7f03b?view=analysis&analysisJob=job-c8f7d6c2f7`，顶部“比赛库”返回 | `screens/E3-1-result-in-recording-0720-1213.jpg` |
| E3-7 | 其他录制的旧双摄任务 | **修复后通过**。见下节 | `api/list-sync_20260720_122645_317228-after.json`，`screens/E3-2-recording-0720-1226-after-pr17.jpg` |
| E3-8 | 外接盘只新增任务产物 | 通过。12:13 take 下只新增任务目录、`analysis/multiview/mvr_fd6175dbc594`，以及 PB-015 同步发布写入的 `timeline/` 文件。视频和 PTS 的修改时间未变，其他 take 没有改动 | `find -newer` 对比发布前备份的时间 |

## E3-7：8 月旧双摄任务显示“来源未知”

- **现象**：在 `2b0fe85` 上，44 个公开任务中有 10 个双摄任务为 `unknown`：12:26 录制（`ct_6949bef776a5`）9 个、12:42 录制（`ct_2fc44dbdc47f`）1 个，都是 8 月 25–30 日的联合跟踪任务。12:26 录制页只显示 1 个任务。报告仍能打开（`/report` 返回 200）。
- **原因**：这些任务没有 `multiviewViews`，两路视频、机位、相机只登记在 `jointViewInputs`，而 `resolve_job_source` 只读前者。
- **修复**：PR 17（`53e58d4`，已合并为 `b9e91ec`）在 `multiviewViews` 为空时改读 `jointViewInputs`，仍要求与登记的绑定完全一致，结果不写回。
- **复核**：更新到 `b9e91ec` 后，28 个双摄任务全部 `verified_recording`。12:13、12:26、12:42 三条录制页分别列出 7、10、2 个任务，没有错归。

## 未覆盖与说明

- 剩下 16 个单摄旧任务为 `unknown`：15 个是 7–10 月上传的测试视频，没有录制来源；1 个只声明了 Take `ct_229ab7a036e5`、没有录制会话 ID，核验返回 `recording_source_not_found`。按规格不放宽。
- 本次只验收 0–120 秒短窗口，没有跑全长任务。
- 07-18～19 的 5 条录制在只读演练中会被拒绝分析，本次没有在真实数据上再发起。
