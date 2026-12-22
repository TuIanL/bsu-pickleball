## Why

PB-034 合并后（main d08bb84）在 Mac 正式环境抽查：打开比赛库约 2 分钟，后端收到约 2,700 个 `/api/videos/{id}/stream` 分段请求。原因是 9 个旧素材没有 poster（`library-cover-poster` 上线前录制/合并，从未生成过，也没有补生成工具），卡片按现行规格回退到「视频流首帧」，直接从外接盘（Elements）读视频，拖慢比赛库并占用磁盘带宽。

代码层面放大请求数的点：

- `CoverVideo` 未命中会话缓存时，同时挂一个 DOM `<video preload="metadata">` 和一个离屏抓帧 `<video>`；双摄卡左右两半各一套，一张卡最多 4 路流。
- 旧的双摄合并视频是分片 MP4（moof/mdat），浏览器拿不到完整索引，会对同一文件反复发 Range 请求（推断，实施时用请求日志确认）。
- 预录双摄导入（`prerecorded`）卡片在 `LibraryCard` 里被 `showImportedDualCover` 强制丢弃 `thumbnailUrl`，即使每路机位已有 poster 也一律走视频流。
- 抓帧结果只缓存在内存，刷新即失效。

比赛库是封面网格，不是播放器，网格里不应读视频流。

## What Changes

- **BREAKING（行为）** 比赛库卡片封面只用预生成 poster 图：poster 缺失或加载失败时显示中性占位，**不再**回退到视频流首帧，不再创建任何 `<video>` 元素。
- 预录双摄（`prerecorded`）卡片改用两路机位各自的 poster 图左右拼接，缺哪路哪路占位，保留「双摄」角标。
- 移除 `CoverVideo` 的视频解码与会话内 dataURL 缓存（poster 走浏览器 HTTP 缓存，端点已有 `Cache-Control` + `ETag`）。
- 新增存量补生成脚本 `backend/scripts/backfill_posters.py`：默认只列清单（dry-run），`--apply` 才生成；只新增 `*.poster.jpg`，不改写、不删除任何视频；源文件不可读（外接盘未挂载）时跳过并报告；已有 poster 不覆盖。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `library-cover-preview`：封面降级链路改为「poster → 中性占位」；双摄拼接改为按机位 poster 图；删除「封面会话内缓存」要求。
- `library-cover-poster`：「未生成 poster」与「抽帧失败非阻断」改为占位降级；`libraryAdapter` 增加预录双摄按机位 poster 映射；新增「存量 poster 补生成工具」要求。

## Non-goals

- 不在 poster 端点 404 时自动后台生成（会在请求时写素材目录，暂不做）。
- 不改详情页 / 播放器的视频播放逻辑。
- 不改 poster 生成时机、抽帧算法与存储位置。
- 本变更不在真实素材上执行补生成；9 张封面的补生成需负责人看过 dry-run 清单并批准后另行执行。

## Impact

- 前端：`src/components/library/LibraryCard.tsx`、`LibraryCover.tsx`、`CoverVideo.tsx`（删除或改为纯图片组件）、`src/services/libraryAdapter.ts`（预录双摄按机位 poster URL）及对应测试。
- 后端：新增 `backend/scripts/backfill_posters.py` 与 `backend/tests/test_backfill_posters.py`；复用 `app.services.cover_poster.generate_poster` / `poster_path_for`，不改 API、不改数据结构。
- 运行时：比赛库打开后对 `/api/videos/*/stream` 的请求应降为 0。
- 风险：没有 poster 的卡片从「有画面」变为「占位」。通过补生成脚本覆盖存量即可消除；新素材收尾时已自动生成 poster。
