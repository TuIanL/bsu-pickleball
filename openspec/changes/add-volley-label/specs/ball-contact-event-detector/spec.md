## ADDED Requirements

### Requirement: 双机位截击判定
双摄主链 SHALL 在双机位击球和双机位落地都可用时，为每次击球判断是否为截击，并把结论写入 `ShotEvent.is_volley`，把方法、原因和最低球高写入 `provenance.volley_detection`。只有上一拍与这一拍分在球网两侧、中间没有落地、且球高全程离地时，`is_volley` 才 SHALL 为 `true`。证据不足时 `is_volley` MUST 为空。

#### Scenario: 球没落地就被打回
- **WHEN** 对面打来的球在两次击球之间没有落地，且球高全程不低于安全高度
- **THEN** `is_volley` SHALL 为 `true`

#### Scenario: 球先落地
- **WHEN** 两次击球之间检测到落地
- **THEN** `is_volley` SHALL 为 `false`

#### Scenario: 半截击或漏检的落地
- **WHEN** 没有检测到落地，但球高曾低于安全高度
- **THEN** `is_volley` SHALL 为空，原因记为 `ball_near_ground`

#### Scenario: 球被挡住
- **WHEN** 有一段时间看不到球，且空档两侧的飞行都不能证明球没有落地
- **THEN** `is_volley` SHALL 为空，原因记为 `ball_unseen`

#### Scenario: 标定不可信
- **WHEN** 没有检测到落地，且落地时刻算出的球高明显不为零或落地次数不足以检查标定
- **THEN** `is_volley` SHALL 为空，原因记为 `height_unreliable`

#### Scenario: 发球
- **WHEN** 一次击球是发球
- **THEN** `is_volley` SHALL 为空
