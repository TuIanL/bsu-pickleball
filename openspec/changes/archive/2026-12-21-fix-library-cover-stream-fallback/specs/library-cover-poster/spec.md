## MODIFIED Requirements

### Requirement: poster 经 serving 端点暴露并可缓存刷新

系统 SHALL 通过 `GET /api/videos/{video_id}/poster` 服务与视频同目录落盘的 poster 图；响应 SHALL 携带 `ETag` / `Last-Modified` 条件缓存头（等效 `?v=<mtime>` 缓存击穿），以便重新合并覆盖同名 poster 后浏览器自动刷新。前端 SHALL 由已注册 video_id 派生 poster URL（与 `getVideoStreamUrl` 同模式），不新增 catalog 字段。

#### Scenario: poster 已生成
- **WHEN** 某素材已生成 poster 且前端请求 `/api/videos/{video_id}/poster`
- **THEN** 端点 SHALL 返回 `image/jpeg` 与 `ETag` / `Last-Modified` 响应头
- **AND** 前端 SHALL 由该 video_id 派生 `thumbnailUrl`

#### Scenario: 重新合并后缓存刷新
- **WHEN** 视频被重新合并且同名 poster 被覆盖
- **THEN** 新 poster 的 `ETag` / `Last-Modified` SHALL 变化
- **AND** 浏览器 SHALL 按条件请求语义重新拉取，不展示陈旧封面

#### Scenario: 未生成 poster
- **WHEN** 素材尚未生成 poster（如待合并、抽帧失败、存量素材未补生成）
- **THEN** 端点 SHALL 返回 404
- **AND** 比赛库封面 SHALL 显示中性占位，不回退读取视频流

### Requirement: libraryAdapter 映射 thumbnailUrl

`libraryAdapter` SHALL 由已注册 video_id 派生 `thumbnailUrl`（双摄取 `default_analysis_video_id` 优先，其次任一注册机位），覆盖 `sync_recording`、`recording`、`upload` 三类来源；预录双摄导入（`prerecorded`）SHALL 额外派生按机位的 `cameraPosterSources`。无可用 video_id 时保持未定义，由封面占位处理。

#### Scenario: 双摄素材映射 poster
- **WHEN** sync recording 存在 `default_analysis_video_id`（或任一 `registered_video_ids`）
- **THEN** `buildLibraryItems` / `resolveLibraryItemByRef` 组装出的 view model SHALL 将 `thumbnailUrl` 设为该 video_id 派生 URL

#### Scenario: 预录双摄映射按机位 poster
- **WHEN** 预录双摄导入素材登记了 `cam_1` 和/或 `cam_2` 视频
- **THEN** view model SHALL 将 `cameraPosterSources.cam_1` / `cam_2` 设为对应 video_id 派生的 poster URL，缺失的机位不填

#### Scenario: 单摄与上传素材映射 poster
- **WHEN** recording 存在 `video_id`，或 upload video catalog 存在 `id`
- **THEN** 对应 view model SHALL 设置 `thumbnailUrl` 为该 id 派生 URL

#### Scenario: 无可用 video_id
- **WHEN** 素材无任何已注册机位/默认分析视频
- **THEN** `thumbnailUrl` 与 `cameraPosterSources` SHALL 为 undefined

### Requirement: 抽帧失败非阻断

poster 抽帧 SHALL 包在容错逻辑内；任一来源抽帧失败 SHALL 仅记录 warning 且不落盘 poster 文件，不得让视频登记、合并或导入失败；比赛库封面 SHALL 显示中性占位。

#### Scenario: ffmpeg/解码不可用
- **WHEN** 抽帧工具不可用或视频无法解码
- **THEN** 系统 SHALL 跳过 poster 生成，不留半成品文件
- **AND** 比赛库封面 SHALL 显示中性占位，不读取视频流

## ADDED Requirements

### Requirement: 存量 poster 补生成工具

系统 SHALL 提供离线脚本 `backend/scripts/backfill_posters.py`，为已登记但缺少 poster 的视频补生成 poster。脚本 SHALL 默认只列清单（dry-run），仅在显式 `--apply` 时生成；SHALL 只新增 `*.poster.jpg` 文件，不得改写或删除任何视频、登记 JSON 或已存在的 poster；不得依赖后端服务处于运行状态。

#### Scenario: 默认 dry-run 列清单
- **WHEN** 不带 `--apply` 运行脚本
- **THEN** 脚本 SHALL 输出每个已登记视频的 video_id、视频路径、目标 poster 路径及分类（`has_poster` / `missing` / `source_unavailable`）与汇总计数
- **AND** SHALL NOT 在磁盘上创建或修改任何文件

#### Scenario: apply 只补缺失项
- **WHEN** 带 `--apply` 运行
- **THEN** 脚本 SHALL 仅对分类为 `missing` 的视频调用既有 `generate_poster`
- **AND** 已存在的 poster SHALL 保持不变，视频文件的大小与 mtime SHALL 保持不变

#### Scenario: 源视频不可读
- **WHEN** 某视频路径不存在或不可读（如外接盘未挂载）
- **THEN** 脚本 SHALL 将其分类为 `source_unavailable` 并跳过，不中断其余条目

#### Scenario: 限定范围
- **WHEN** 通过 `--video-id` 指定一个或多个视频
- **THEN** 脚本 SHALL 只处理这些视频
