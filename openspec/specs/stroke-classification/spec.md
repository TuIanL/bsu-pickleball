# stroke-classification Specification

## Purpose
对双摄分析中已确认的回合内击球判断正手或反手，把结果和来源写入击球事件，并在视频画面的击球人身上显示发球、正手或反手。把握不足时不给结论，失败不影响其余分析。

## Requirements

### Requirement: 只对已确认的回合内击球分类

系统 SHALL 只对归属已确认、具有击球人、触球时刻和所属回合的非发球击球判断正手或反手。系统 MUST NOT 为了分类而新增击球事件，或修改击球时刻与击球人。

#### Scenario: 已确认的回合内击球
- **WHEN** 一次非发球击球的归属为 `confirmed`，且有击球人、触球时刻和所属回合
- **THEN** 系统对该次击球执行正手 / 反手判断

#### Scenario: 归属未确认
- **WHEN** 一次击球的归属为 `ambiguous` 或 `unassigned`
- **THEN** 系统 SHALL NOT 对其推理，`stroke_type` 保持为空

#### Scenario: 发球
- **WHEN** 一次击球的 `stage` 为 `serve`
- **THEN** 系统 SHALL NOT 使用模型判断，`stroke_type` 保持为空

### Requirement: 使用击球人成像更大的机位

系统 SHALL 在触球前 0.6 秒到触球后 0.4 秒内，只用击球人的真实观测框比较各机位，并以框高中位数最大的机位为主提取骨架。系统 MUST NOT 使用预测或投影得到的框。当对面机位的框高中位数不低于 80 px、可用帧不少于 12，且看到的是击球人正面时，系统 SHALL 将其骨架左右翻转后单独判断，再与主机位的概率合并；否则 SHALL 只用主机位的结果。

#### Scenario: 两个机位都能看到击球人
- **WHEN** 击球人在两个机位的框高中位数分别为 346 px 和 120 px，且后者看到击球人正面
- **THEN** 系统以 346 px 的机位为主、合并 120 px 机位的判断，并在来源信息中记录两个机位各自的概率

#### Scenario: 两个机位互相矛盾
- **WHEN** 主机位的反手概率为 0.97，对面机位为 0.02
- **THEN** 合并后的把握不足，系统不显示正手或反手

#### Scenario: 对面机位不可用
- **WHEN** 对面机位读取失败、帧数不足、人太小或看到的也是背面
- **THEN** 系统只用主机位的结果

#### Scenario: 击球人太小
- **WHEN** 最大机位的框高中位数低于 150 px
- **THEN** 系统不输出正反手，原因记为 `player_too_small`

#### Scenario: 可用画面不足
- **WHEN** 主机位在窗口内的可用帧少于 12
- **THEN** 系统不输出正反手，原因记为 `insufficient_frames`

### Requirement: 把握不足时不给出动作

系统 SHALL 仅在正手或反手的概率不低于 0.7 时写入 `stroke_type`，取值限定为 `forehand` 或 `backhand`。否则 `stroke_type` MUST 为空，并保留概率与原因。

#### Scenario: 把握足够
- **WHEN** 反手概率为 0.12
- **THEN** `stroke_type` 为 `forehand`，状态为 `classified`

#### Scenario: 反手把握足够
- **WHEN** 反手概率为 0.88
- **THEN** `stroke_type` 为 `backhand`，状态为 `classified`

#### Scenario: 把握不足
- **WHEN** 反手概率为 0.47
- **THEN** `stroke_type` 为空，状态为 `withheld`，原因为 `low_confidence`，并保留概率 0.47

### Requirement: 结果可追溯且失败不影响分析

系统 SHALL 在击球事件的来源信息中记录状态、原因、模型版本、机位、框高、帧数与概率，且 MUST NOT 记录本机绝对路径。分类失败、停用或运行环境缺失时，系统 SHALL 照常生成其余击球与回合数据。

#### Scenario: 骨架运行环境缺失
- **WHEN** RTMPose 配置或依赖不可用
- **THEN** 击球事件产物照常写出且状态不变，所有 `stroke_type` 为空，产物级来源信息说明跳过原因

#### Scenario: 单次击球推理失败
- **WHEN** 某一次击球推理抛出异常
- **THEN** 该次状态记为 `failed`，其余击球继续处理

### Requirement: 在击球人身上显示动作标签

视频分析画面 SHALL 在触球前 0.2 秒到触球后 0.8 秒，在击球人的人体框上方显示发球、正手或反手。人体框上方空间不足时，标签 SHALL 改放在人体框靠画面中间的一侧，该侧会盖住别的球员时换到另一侧，两侧都不行才放在下方，避免看起来像是别人的动作。标签边框 SHALL 使用该球员的身份颜色。标签 SHALL 在只显示骨架时同样可见，并可由用户单独关闭。没有结论的击球 MUST NOT 显示动作标签。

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
- **WHEN** 一次非发球击球的 `stroke_type` 为空
- **THEN** 画面不显示动作标签，也不显示错误提示

### Requirement: 已有任务可以安全补算

系统 SHALL 提供对已完成双摄任务补算动作标签的命令。该命令默认 MUST NOT 写入任何文件；正式写入前 SHALL 备份原产物，且只改变动作类型与来源信息。

#### Scenario: 默认预览
- **WHEN** 不带写入参数运行补算命令
- **THEN** 命令输出每次击球的判断结果，任务目录不发生变化

#### Scenario: 正式写入
- **WHEN** 带写入参数运行补算命令
- **THEN** 命令先备份原击球事件产物，再写入标签，其余字段与原产物一致
