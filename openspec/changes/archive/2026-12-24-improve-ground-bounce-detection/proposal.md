## Why

双摄分析现在用单机位 `BounceDetector` 判断落地。在 2026-07-20 比赛的前 120 秒里，14 次真实落地只找到 3 次，还在回合中误报 7 次；很多落地被当成了击球。后续识别截击要先知道球在击打前有没有落地，现有结果不够用。

球的跟踪本身没有问题，问题在判定规则：它要求 20 帧（0.67 秒）不间断的轨迹，把飞行最高点和落地同等对待，也不比较两个机位。

## What Changes

- 新增双机位落地判定 `GroundBounceDetector`：在每个时刻前后各拟合几帧直线，按球场比例换算成英尺/秒，再用竖直和水平速度的变化区分落地、击球和飞行最高点。
- 双摄主链使用新规则；任一机位缺少可用球场标定时退回旧规则，产物诊断里的 `bounce_method` 说明用了哪一种。
- 任一机位确认的落地都会抑制两个机位在同一时刻的击球候选，抑制窗口改为落地前 0.08 秒、落地后 0.045 秒。
- 两个机位都看到落地时，落点取两个机位地面投影的平均。

不改单摄流程、数据库、API 和前端；不重算已有分析结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `landing-point-authority`：落地事件改由双机位共同判定，不再沿用参考机位的旧检测器。
- `ball-contact-event-detector`：双摄主链使用新的抑制窗口，并跨机位生效。

## Impact

- `backend/app/vision/multiview/ball_stereo/ground_bounce_detector.py`（新增）、`canonical_runner.py`
- 重新分析双摄任务后，落点、击球和回合统计会变化；已发布的任务保持原样。
- 前 120 秒的判定耗时由约 0.5 秒变为约 2 秒。
