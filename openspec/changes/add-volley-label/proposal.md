## Why

动作标签目前只有发球、正手和反手。击球（PB-045）和落地（PB-043）判定已经可靠，可以进一步分出截击：来球没落地就被打回去。

## What Changes

- 新增 `VolleyDetector`：两拍之间没有落地，并且球的高度全程离地，才判为截击；球被挡住、离地太近或标定不可信时不下结论。
- 结论写入现有的 `ShotEvent.is_volley`，来源写入 `provenance.volley_detection`。
- 视频上的动作标签和回合时间线显示"正手截击""反手截击"，左右手判断不出时显示"截击"。
- 标签宽度随字数变化。

本次只做截击，不做 dink 等其他动作。不改单摄流程、数据库和 API 结构；不重算已有分析结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `ball-contact-event-detector`：双摄主链为每次击球给出是否截击的结论。
- `stroke-classification`：动作标签增加截击。

## Impact

- `backend/app/vision/multiview/ball_stereo/volley_detector.py`（新增）、`contact_turn_detector.py`、`canonical_runner.py`
- `backend/app/services/canonical_shot_rally_events.py`
- `src/services/strokeLabels.ts`、`src/components/platform/VideoAnalysisCard.tsx`
- 重新分析双摄任务后才会出现截击标签；已发布的任务保持原样。
