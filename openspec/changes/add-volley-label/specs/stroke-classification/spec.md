## MODIFIED Requirements

### Requirement: 在击球人身上显示动作标签

视频分析画面 SHALL 在触球前 0.2 秒到触球后 0.8 秒，在击球人的人体框上方显示发球、正手或反手；`is_volley` 为 `true` 时 SHALL 显示正手截击或反手截击，正反手没有结论时显示截击。人体框上方空间不足时，标签 SHALL 改放在人体框靠画面中间的一侧，该侧会盖住别的球员时换到另一侧，两侧都不行才放在下方，避免看起来像是别人的动作。标签边框 SHALL 使用该球员的身份颜色。标签 SHALL 在只显示骨架时同样可见，并可由用户单独关闭。没有结论的击球 MUST NOT 显示动作标签。

#### Scenario: 正手击球
- **WHEN** 播放到一次 `stroke_type` 为 `forehand` 的击球触球时刻，且该球员当前有人体框
- **THEN** 该球员上方显示"正手"，其他球员不显示

#### Scenario: 远端球员贴近画面顶边
- **WHEN** 击球人的人体框上方放不下标签
- **THEN** 标签显示在该球员身侧，不落在近端球员头上

#### Scenario: 已确认的发球
- **WHEN** 播放到一次归属已确认且 `stage` 为 `serve` 的击球
- **THEN** 发球球员上方显示"发球"

#### Scenario: 没有结论
- **WHEN** 一次非发球击球的 `stroke_type` 为空，且 `is_volley` 不为 `true`
- **THEN** 画面不显示动作标签，也不显示错误提示

#### Scenario: 截击
- **WHEN** 播放到一次 `stroke_type` 为 `forehand` 且 `is_volley` 为 `true` 的击球
- **THEN** 该球员上方显示"正手截击"

#### Scenario: 是否截击没有结论
- **WHEN** 一次击球的 `is_volley` 为空
- **THEN** 画面只显示正手或反手，不提示截击判断失败
