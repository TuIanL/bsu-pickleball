## Why

双摄分析现在在单个机位的图像里找球的方向或速度突变来判断击球。2026-07-20 两场比赛里逐帧核对的 117 次击球，旧规则只找到 84 次，同时在回合内多报 191 次：落地、飞行最高点和检测抖动都会触发，球在触拍前后被身体挡住时又会漏掉。球员归属、正反手标签和回合统计都建立在击球上，误差会一路传下去。

## What Changes

- 新增双机位击球判定 `ContactTurnDetector`：用两个机位的球点三角化出球沿场地长边的位置，位置掉头就是一次击球；发球按「底线附近几乎不动，随后快速飞出」单独判断。
- 触拍时球被挡住时，用前后两段飞行的直线求交点得到击球时刻。
- 三角化使用只由四角标定得到的相机，不使用经过球网标记微调的相机：现有球网标记有偏差，会让三角化方向出错。
- 两个机位刚重新找到球时的未锁定点只用于击球判定，不进入正式球路。
- 击球同时记录两个机位在触拍附近的球点；球员在其中一个机位没被跟踪到时，可以靠另一个机位确定是谁打的。
- 缺少可用相机、共同看到的球点太少或三角化误差过大时退回旧规则，产物诊断里的 `hit_method` 说明用了哪一种。

不改单摄流程、数据库、API 和前端；不重算已有分析结果。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `ball-contact-event-detector`：双摄主链的击球改由两个机位共同判定，不再受附近落地抑制。

## Impact

- `backend/app/vision/multiview/ball_stereo/contact_turn_detector.py`（新增）、`canonical_runner.py`、`backend/app/vision/multiview/roster_hits.py`、`backend/app/services/multiview_joint_executor.py`
- 重新分析双摄任务后，击球、飞行段、球员归属和回合统计会变化；已发布的任务保持原样。
