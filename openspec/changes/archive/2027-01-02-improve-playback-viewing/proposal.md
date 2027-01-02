## Why

负责人在 Mac 上看 2026-07-20 比赛的回放时发现：画面右下角有两条进度条，其中一条不能拖；4K 全屏时球场地图不到画面宽度的 4%；普通模式展开地图会盖住全屏按钮；四角的信息框挡画面；地图下方的速度逐帧闪烁、看不懂；回合间歇里拿着球走动也在画球路。另外查出播放中拖动进度条后，自动跳过会停止工作，但按钮仍显示“开”。

## What Changes

- 播放器只保留一条进度条；区间配色保留，尚未分析的时间画斜纹。
- 普通模式下机位、图层开关在画面上方，进度条和播放控制在画面下方；画面上只有用户主动展开的地图。全屏时上下两条控制栏浮在画面上，播放中静止 3 秒自动隐藏。
- 场地、赛制和各图层状态收进说明面板；画面上只在图层加载失败时提示。
- 球场地图按画面高度缩放，可选小、中、大并记住选择。
- 地图下方固定显示每名球员最近 1 秒的平均移动速度，每秒刷新 2 次；去掉球层状态、弹跳数和球员数。
- 有正式回合切分时，回合间歇不显示球、球路和落点。
- 播放中拖动后，自动跳过从落点继续生效，落点本身不被移动。

只改前端显示，不改分析、数据库、API，不重算已有结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `video-overlay-hud`：地图尺寸、速度摘要、状态信息位置，新增回合间歇隐藏球层和控制栏布局。
- `auto-skip-non-play-playback`：播放中拖动后自动跳过继续生效。
- `auto-rally-playback-cues`：进度条标出尚未分析的时间。

## Impact

- `src/components/platform/VideoAnalysisCard.tsx`、`CourtMinimap.tsx`、`src/hooks/useAutoRallyPlayback.ts`、`src/hooks/usePlayerChrome.ts`（新增）、`src/services/videoOverlayHud.ts`、`src/pages/VisionPage.tsx`、`src/index.css`
