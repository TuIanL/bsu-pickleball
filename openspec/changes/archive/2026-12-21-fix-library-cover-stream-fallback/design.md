## Context

现行链路（main 2b0fe85）：

```
libraryAdapter → { thumbnailUrl: /poster, coverVideoUrl / cameraCoverSources: /stream }
LibraryCard:  thumbnailUrl ? <img onError→丢弃> : LibraryCover(CoverVideo → <video> + 离屏抓帧)
```

`CoverVideo` 只被比赛库使用（`LibraryCover`）。poster 端点已带 `Cache-Control: public, max-age=3600` 与 `ETag`，浏览器缓存足够，不需要会话内 dataURL 缓存。

## Goals / Non-Goals

**Goals**：比赛库网格零视频流请求；存量素材可安全补齐 poster；预录双摄卡显示两路 poster。

**Non-Goals**：见 proposal。

## Decisions

### D1 封面只用图片，缺失即占位

`LibraryCard` 封面分支改为：

1. 双摄且有按机位 poster（`cameraPosterSources`，预录导入）→ 左右两张 `<img>`，各自 `onError` → 该半幅中性占位，右上角「双摄」角标。
2. 否则有 `thumbnailUrl` → 单张 `<img loading="lazy">`；`onError` → 中性占位（现有球场线纹理 + `Video` 图标）。sync 双摄 merged poster 仍补「双摄」角标。
3. 都没有 → 中性占位。

任何分支都不渲染 `<video>`，不访问 `coverVideoUrl` / `cameraCoverSources` 的 stream URL。

备选：保留视频回退但加 IntersectionObserver 懒加载、单元素抓帧。否决：仍会在外接盘上读视频，且分片 MP4 的 Range 放大无法从前端根治。

### D2 预录双摄映射按机位 poster

`libraryAdapter` 预录导入（当前约在 `libraryAdapter.ts:349`）新增 `cameraPosterSources: { cam_1?: getVideoPosterUrl(cam_1), cam_2?: getVideoPosterUrl(cam_2) }`。`cameraCoverSources` 等 stream 字段如被详情页/其它组件使用则保留，仅封面不再使用；若确认无其它使用方，可一并删除（实施时 grep 决定，并在 tasks 中注明）。

### D3 删除 CoverVideo 解码与内存缓存

`CoverVideo.tsx` 的 `captureFrame` / `FRAME_CACHE` 删除；`LibraryCover` 改为纯图片布局组件（单图 / 左右双图）。相应测试改写。

### D4 补生成脚本

`backend/scripts/backfill_posters.py`，风格对齐 `backfill_playback_mp4.py`：

- 枚举：`VideoService().list_videos()`（已登记视频，含 merged 与预录导入副本），可用 `--video-id` 多次指定只处理部分。
- 分类：`has_poster`（跳过）/ `missing`（待生成）/ `source_unavailable`（视频路径不存在或不可读，如外接盘未挂载，跳过）。
- 默认 dry-run：打印清单（video_id、来源、视频路径、目标 poster 路径、分类）与汇总计数；`--json` 输出机器可读结果。
- `--apply`：仅对 `missing` 调 `generate_poster(path)`；逐条报告 ok / failed；失败不留半成品（`generate_poster` 已保证）。
- 安全约束：不覆盖已存在 poster；不写视频文件；不删除任何文件；不需要后端服务在运行；不修改登记 JSON。
- 数据根目录沿用后端现有存储配置（环境变量 / 默认路径），脚本打印实际使用的数据根，便于确认指向哪套数据。

## Risks / Trade-offs

- [没有 poster 的卡片变成占位] → 补生成脚本；新素材已自动生成。
- [外接盘未挂载时 dry-run 把素材列为 source_unavailable] → 清单里明确区分，负责人挂盘后再跑。
- [`list_videos` 可能包含测试/临时视频] → dry-run 清单给负责人确认后再 apply，可用 `--video-id` 限定范围。

## Migration Plan

1. 合并前端 + 脚本（不触碰真实数据）。
2. 正式环境重启时机由负责人决定（避开正在进行的重跑与 E3 验收）。
3. 负责人在 Mac 上跑 dry-run → 审清单 → 批准后 `--apply`。
4. 回滚：代码 revert；补生成的 `*.poster.jpg` 可按清单删除（删除需负责人确认）。
