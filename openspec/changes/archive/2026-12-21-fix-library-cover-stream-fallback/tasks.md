## 0. 隔离与前置

- [x] 0.1 在独立 git worktree 与新分支上工作（不在正式运行目录内改代码、不重启正式网站、不访问外接盘）
- [x] 0.2 grep `coverVideoUrl` / `cameraCoverSources` / `CoverVideo` / `getCachedFrame` 的全部使用方，记录哪些字段在比赛库封面之外仍被使用（结论写入本节备注）

> 0.2 检索备注：全仓检索未发现旧字段的运行时正向消费者；当前测试仅以 `not.toHaveProperty` 断言 view model 不再暴露 `coverVideoUrl` / `cameraCoverSources`。`CoverVideo` 与 `getCachedFrame` 只出现在本次变更说明、基础规格及归档记录中，没有其它组件使用方；`getVideoStreamUrl` 仍供其它播放入口使用，因此保留该 helper。基础规格与历史记录仍保留旧链路说明，本次 change 的规格 delta 已改为 poster-only，归档时再同步基础规格。

## 1. 前端：封面只用 poster

- [x] 1.1 `libraryAdapter`：预录双摄导入分支新增 `cameraPosterSources`（按机位 `getVideoPosterUrl`），`LibraryItemViewModel` 类型补字段；`buildLibraryItems` 与 `resolveLibraryItemByRef` 两条路径一致
- [x] 1.2 `LibraryCover` 改为纯图片布局：单图 / 左右双图（各半幅 `object-cover`，各自 `onError` → 半幅中性占位）+「双摄」角标；不渲染 `<video>`
- [x] 1.3 `LibraryCard`：删除 `showImportedDualCover` 丢弃 `thumbnailUrl` 的逻辑；封面分支按 design D1 顺序；`thumbnailUrl` `onError` → 中性占位，不再进入视频流分支
- [x] 1.4 删除 `CoverVideo.tsx` 的 `captureFrame` / `FRAME_CACHE` 等视频解码与缓存代码（组件若无其它使用方则整个删除）；比赛库封面路径不再引用 stream URL
- [x] 1.5 若 0.2 确认 `coverVideoUrl` / `cameraCoverSources` 无其它使用方，从 view model 删除；否则保留并加注释「封面不使用」

## 2. 前端测试

- [x] 2.1 `LibraryCard.test`：poster 404（触发 img error）→ 渲染占位且 DOM 中无 `video` 元素
- [x] 2.2 `LibraryCard.test` / `LibraryCover.test`：预录双摄渲染两张 `img`（src 为两路 poster URL）+「双摄」角标；一路 error → 该半幅占位
- [x] 2.3 `LibraryCard.test`：sync 双摄 merged poster → 单图 +「双摄」角标
- [x] 2.4 `libraryAdapter.test`：预录双摄 `cameraPosterSources` 映射；缺一路时只填一路
- [x] 2.5 删除/改写依赖 `CoverVideo` 缓存的旧测试；`npm run lint`、`npx tsc -b`、相关 vitest 全过

## 3. 后端：补生成脚本

- [x] 3.1 新增 `backend/scripts/backfill_posters.py`（风格对齐 `backfill_playback_mp4.py`）：枚举 `VideoService.list_videos()`；分类 `has_poster` / `missing` / `source_unavailable`；默认 dry-run；`--apply`、`--video-id`（可多次）、`--json`；启动时打印实际数据根目录
- [x] 3.2 apply 仅对 `missing` 调 `generate_poster`；逐条输出 ok / failed；绝不覆盖已有 poster、不写视频、不删文件、不改登记 JSON
- [x] 3.3 新增 `backend/tests/test_backfill_posters.py`（只用 tmp 目录 + 测试生成的小视频，不碰真实数据）：dry-run 不写盘；apply 只补缺失项；已有 poster 不被覆盖；源缺失归为 `source_unavailable`；`--video-id` 限定范围；apply 前后视频文件 size/mtime 不变
- [x] 3.4 `pytest backend/tests/test_backfill_posters.py backend/tests/test_cover_poster.py` 通过

## 4. 规格与证据

- [x] 4.1 `openspec validate fix-library-cover-stream-fallback --strict` 通过
- [x] 4.2 在 worktree 内用测试数据起一次本地前后端（非正式端口/非正式数据），打开比赛库 2 分钟，统计 `/api/videos/*/stream` 请求数为 0；截图或日志放到 `review/` 下（方法、结果与截图见 `review/4.2-local-evidence.md`）

## 5. 负责人执行（不在 Apply 范围内，需批准）

- [x] 5.1 待正式环境的重跑与 E3 验收结束后，负责人在 Mac 正式数据上运行 `backfill_posters.py`（dry-run），清单贴回 Notion PB-041
  - 2026-12-21（main cc6c138）：229 条登记视频，6 有 poster、62 缺失、161 源不存在（7 月旧测试录制）。比赛库 51 张卡中 28 张可补，21 张双摄卡无登记视频只能占位。原「9 张」无法逐条对应，按实际清单执行。
- [x] 5.2 负责人批准后挂载 Elements 盘运行 `--apply`，刷新比赛库核对 ~~9~~ 28 张卡均显示封面
  - 负责人批准只补比赛库 28 张卡（`--video-id` 限定）：28 ok / 0 failed；11 张在 Elements、17 张在本机；28 个源视频 size 与 mtime 与执行前一致；无临时文件残留；28 个 `/poster` 均 200。
- [x] 5.3 正式环境部署后复测：打开比赛库 2 分钟，`/stream` 请求数为 0
  - 无界面 Chrome 打开 `/library` 并滚动 2 分钟：`/stream` 0 次，`/poster` 30 次全部 200；页面 30 张封面、21 个占位、无 `<video>`。
