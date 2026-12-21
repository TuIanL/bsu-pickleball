# library-cover-preview Specification

## Purpose

定义素材库封面预览：按来源分派的封面渲染，只使用预生成 poster 图片，缺失时显示中性占位，比赛库网格不读取视频流。

明确预生成封面、不同来源素材和占位之间的选择顺序，使比赛库预览能够按素材可用性一致地呈现。
## Requirements
### Requirement: 封面渲染按来源分派

封面渲染 SHALL 依据素材来源分派布局：单摄/上传为单画面，双摄为左右双机位拼接。所有布局 SHALL 只使用预生成 poster 图片，不得为封面读取视频流。

#### Scenario: 单摄或上传封面
- **WHEN** 素材的 `sourceType` 为 `recording`（单摄）或 `upload`
- **THEN** 封面 SHALL 以单画面 `object-cover` 全幅显示该素材的 poster 图

#### Scenario: 双摄 merged poster
- **WHEN** 素材为双摄 `sync_recording` 且 `thumbnailUrl`（merged poster）可用
- **THEN** 封面 SHALL 以该单张图片全幅显示（merged 帧天然左右拼接）
- **AND** 封面 SHALL 带「双摄」标识

#### Scenario: 双摄封面左右拼接
- **WHEN** 素材为预录双摄导入且 `cameraPosterSources` 存在
- **THEN** 封面 SHALL 将 `cam_1`（左）与 `cam_2`（右）的 poster 图各占半幅 `object-cover` 拼接显示
- **AND** 封面 SHALL 带「双摄」标识，使用户一眼识别为双视角联动任务

#### Scenario: 双摄某一路 poster 缺失
- **WHEN** 素材为双摄按机位拼接，但某一路 poster 未提供或加载失败
- **THEN** 缺失那一半 SHALL 显示中性占位，不伪造画面，也不读取该机位视频流

### Requirement: 封面优先使用预生成 poster

比赛库卡片封面 SHALL 只以 `<img>` 展示预生成 poster（`thumbnailUrl` 或 `cameraPosterSources`）。poster 缺失或加载失败时 SHALL 显示中性占位；比赛库卡片在任何情况下 SHALL NOT 创建 `<video>` 元素或请求 `/api/videos/{id}/stream`。

#### Scenario: poster 命中直接显示
- **WHEN** 卡片 `thumbnailUrl` 非空且图片加载成功
- **THEN** 封面 SHALL 以 `<img src=thumbnailUrl>` 全幅 `object-cover` 显示
- **AND** 不应为封面创建 `<video>` 元素或触发视频流请求

#### Scenario: poster 加载失败显示占位
- **WHEN** 卡片 `thumbnailUrl` 非空但图片加载失败（如端点返回 404）
- **THEN** 封面 SHALL 切换为中性占位（球场线纹理 + `Video` 图标）
- **AND** SHALL NOT 回退到 `coverVideoUrl` / `cameraCoverSources` 视频流

#### Scenario: 旧视频流字段不再用于封面
- **WHEN** 卡片 `thumbnailUrl` 为空，但旧版 `coverVideoUrl` 或 `cameraCoverSources` 曾可用
- **THEN** 封面 SHALL 显示中性占位，不读取这些旧视频流字段
- **AND** 卡片 SHALL NOT 创建 `<video>` 元素或请求 `/api/videos/{id}/stream`

#### Scenario: 全缺失中性占位
- **WHEN** `thumbnailUrl` 与 `cameraPosterSources` 均无
- **THEN** 封面 SHALL 显示既有中性占位（球场线纹理 + `Video` 图标），不得伪造画面

#### Scenario: 打开比赛库不读视频流
- **WHEN** 用户打开比赛库并停留，任意数量卡片缺少 poster
- **THEN** 前端 SHALL NOT 因封面向 `/api/videos/{id}/stream` 发起任何请求

