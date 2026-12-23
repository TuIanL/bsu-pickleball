# four-player-identification-quality Specification

## Purpose

定义四人识别的质量产物与验收标准：硬不变量、覆盖与缺口指标、新任务上的真实回归，以及 appearance 贡献的消融可验证性。
## Requirements
### Requirement: 四人识别质量产物
系统 SHALL 为真实双打 Job 生成 `four-player-identification-quality.v1`，记录配置阈值、attempted tick 数以及 P1-P4 的 detection/canonical coverage、最长缺口、source track history、reconnect、identity switch、duplicate binding、cross-side、ambiguous 与 quarantined sample 计数。

#### Scenario: 完成双打任务生成逐人摘要
- **WHEN** 真实 doubles Job 完成球员身份分析
- **THEN** 质量产物 SHALL 为 P1-P4 各生成一项结构化摘要
- **AND** SHALL 记录本次运行实际使用的阈值和算法版本

#### Scenario: 旧任务没有质量产物
- **WHEN** 查询未生成该产物的历史 Job
- **THEN** API SHALL 返回结构化 `unavailable`
- **AND** SHALL NOT 伪造通过状态

### Requirement: 四人识别硬不变量

双打正式结果 SHALL 满足同 tick track↔local slot↔global↔canonical 双射，并在连续有效窗口内保持 local slot lineage 的可解释连续性；duplicate binding、一个 source track 同时对应多个 P 槽位、一个 P 槽位同时对应多个 active track、未经受控 reassociation 的 local slot↔global 换绑、正式 cross-side contamination 均 SHALL 为零。无法裁决的样本 SHALL 进入 `ambiguous`/`unresolved` 隔离，不得写入正式 canonical trajectory、heatmap 或 report。

#### Scenario: 同一检测竞争 P1 和 P2

- **WHEN** 同一 tick 的 source track 同时成为 P1 与 P2 候选
- **THEN** 系统 SHALL 至多接受一个绑定
- **AND** 另一项 SHALL 标记 ambiguous/duplicate 并进入隔离诊断

#### Scenario: P2/P4 local slot 发生未确认换绑

- **WHEN** 7–13 秒回归窗口内同一 view 的 local slot 在 P2 与 P4 global 之间切换，但未满足连续 reassociation 和唯一性条件
- **THEN** 该观测 SHALL 不得进入正式 canonical trajectory
- **AND** 质量产物 SHALL 计为 local-slot reassociation violation 或 ambiguous sample

### Requirement: 覆盖与缺口验收
默认验收配置 SHALL 要求 confirmed roster count=4、每名 canonical player coverage≥0.70、每名最长连续缺失≤2.0s、未裁决 identity switch=0；阈值 MAY 经真实 baseline 评审调整，但 MUST 写入配置与产物且不得在同一次验收中静默降低。覆盖与最长缺口 SHALL 从窗口内首个相交回合起至窗口末尾，保留停顿与全窗参考。起点、来源和退回原因 SHALL 可审计。

#### Scenario: P2 长期缺失
- **WHEN** P2 canonical coverage 低于配置阈值或最长缺口超过阈值
- **THEN** 任务质量 SHALL 标记失败或不足
- **AND** SHALL 给出 detection、tracking、slot、association 中的主要断点计数

#### Scenario: 取界与短区间
- **WHEN** 正式计划缺失
- **THEN** 使用 Shot/Rally 成对人工边界，无边界退回窗口起点，若窗口从回合中间开始则取窗口起点
- **AND** 评估区间不足五秒 SHALL 返回 unavailable

#### Scenario: 比较不同口径
- **WHEN** 两个产物评估起点不同
- **THEN** 不作直接比较，旧产物缺字段按全窗读取

### Requirement: 新 Job 真实回归

真实回归 SHALL 创建新 analysis Job 并保存 baseline/new 的结构化对照；刷新旧 artifact SHALL NOT 视为算法回归。固定验收片段 SHALL 覆盖约第 2 秒 P2 可见性、第 4 秒 P2 不误投到 P1、第 7–13 秒 P2/P4 身份与 overlay 稳定性，以及 P2 正式轨迹不进入 P3/P4 对侧区域。

#### Scenario: 新任务改善 P2

- **WHEN** 对同一素材运行变更前 baseline 与变更后新 Job
- **THEN** 新 Job SHALL 满足全部硬不变量
- **AND** minimum per-player coverage、P2 coverage 与 P2 longest gap SHALL 不劣于 baseline

#### Scenario: 7–13 秒 P2/P4 身份稳定

- **WHEN** 检查新 Job 的 `fused-trajectory`、`player-display-diagnostics` 和 `fused-player-overlay`
- **THEN** P2/P4 的 canonical `player_id` SHALL 不发生未经确认的交换
- **AND** 同一 local slot 的 reassociation violation SHALL 为零，ambiguous/unresolved 样本不得进入正式轨迹

#### Scenario: 7–13 秒 overlay 不频闪

- **WHEN** 检查 reference `cam_1` 的 P2/P4 overlay frame 序列
- **THEN** 投影碰撞或几何跳变 SHALL 不发布误导性 synthetic bbox
- **AND** bbox/footpoint SHALL 保持在配置 residual 内，display topology 的短窗 transition count SHALL 不超过配置门限

### Requirement: Appearance 贡献与消融可验证
质量产物 SHALL 记录每名球员的 descriptor availability/quality、template update/freeze、appearance weight、参与裁决次数、支持/冲突次数、camera profile confidence 和 non-discriminative fallback。验收 SHALL 对 appearance disabled/enabled 做消融，确认硬不变量不退化且目标交叉/恢复片段得到改善或保持。

#### Scenario: Appearance 启用后没有正贡献
- **WHEN** enabled 相比 disabled 未改善目标 identity recovery，或增加 identity switch/duplicate/cross-side 任一硬错误
- **THEN** appearance verdict SHALL 标记 no_gain/failed
- **AND** 默认权重 SHALL 保持禁用，不能仅凭特征已实现宣称通过

### Requirement: Candidate recovery funnel is part of four-player quality evidence

真实 doubles 的 `four-player-identification-quality.v1` SHALL 记录 candidate recovery 的 eligible、跨 tick 累积、accepted、ambiguous、rejected 和 expired 计数，并按 P1–P4 报告正式锚点是否确认。候选轨迹 SHALL NOT 被计入正式 P1–P4 coverage，除非它已通过既有 identity/association 门并归属于对应 canonical player。

#### Scenario: 质量产物反映候选恢复
- **WHEN** doubles Job 处理过 candidate evidence
- **THEN** 质量产物 SHALL 包含候选恢复漏斗计数、配置阈值和拒绝原因
- **AND** SHALL 区分正式 coverage 与候选命中

#### Scenario: 身份锚点未确认
- **WHEN** 某 canonical player 仍由 slot fallback 映射且无正式 reference binding
- **THEN** 质量产物 SHALL 将其 mapping 标记为 unconfirmed
- **AND** SHALL NOT 将候选命中计为正式覆盖或身份确认

#### Scenario: 历史产物兼容
- **WHEN** 历史 Job 没有 candidate recovery 字段
- **THEN** API SHALL 返回结构化 unavailable/partial reason
- **AND** SHALL NOT 将缺失字段表示为计数零

### Requirement: 四人识别质量区分感知覆盖与身份确认

真实双打 Job 的质量产物 SHALL 分别报告原始人体检测、local track、global candidate/正式观测、metric-eligible 轨迹及冻结名册确认的逐端/逐人计数、覆盖率、最长缺口和拒绝原因。`mapping_confirmed=false` 导致的 canonical coverage 为零 SHALL 与原始检测为零区分。质量 verdict SHALL 分别指出感知缺失、同端集中、名册绑定失败、长时间无球员及硬不变量失败；`status=completed` 不得被解释为四人识别通过。

#### Scenario: 有检测但身份未确认

- **WHEN** 两机位存在大量人体检测与 global 轨迹，但四个 P 映射均未确认
- **THEN** 质量产物 SHALL 报告非零感知层计数和零正式身份覆盖
- **AND** verdict SHALL 为 fail，原因包含身份绑定失败

#### Scenario: 四槽占用但只在一端有轨迹

- **WHEN** roster_occupied_count=4 而 metric-eligible 样本长期只覆盖一个 canonical 端位
- **THEN** verdict SHALL 为 fail，原因包含端位覆盖不足
- **AND** 产物 SHALL 指出每个缺失槽位的最早可判断点与 `unresolved_no_slot` 等相关拒绝计数

#### Scenario: 全片末段无球员

- **WHEN** 视频仍有可处理帧而所有球员连续缺失超过配置最长缺口
- **THEN** 质量产物 SHALL 记录起止时间和缺失长度
- **AND** 页面 SHALL 明确显示四人识别质量不足

### Requirement: 本次真实双摄素材的新 Job 验收

对 `ct_9997fa5aedf7` 的修复验收 SHALL 创建新 `joint_tracking_v2` Job，使用该 Job 冻结的四人名册，对照 `job-9a640b069a` 的基线产物。通过条件 SHALL 包括四人唯一确认、Team A/B 各两人位于用户确认的 canonical 端位、每人正式 coverage ≥0.70、最长连续缺失 ≤2.0s、未裁决身份互换/重复绑定/正式跨侧污染均为零；同时检查开场、锚点附近、长缺口及末段的 overlay 和热力图。不得靠改写旧产物或调低当次门槛宣称通过。

#### Scenario: 新任务仍只生成同侧 P2/P3

- **WHEN** 新 Job 的有效轨迹仍只覆盖同一端位或任一确认球员 coverage 未过门槛
- **THEN** 验收 SHALL 失败
- **AND** SHALL 保存按检测、local、global、身份审计分层的差异摘要

#### Scenario: 四人全片通过

- **WHEN** 新 Job 达到全部覆盖、缺口、端位与身份硬门槛
- **THEN** 验收 SHALL 保存新旧 Job ID、配置签名、阈值和结构化对照
- **AND** overlay 与热力图 SHALL 只显示经审计确认的 P 身份

### Requirement: 锚点链证据与全窗硬约束

系统 SHALL 从独立绑定审计沿最终轨迹双向核验，逐人输出起点、降级区间、原因、冲突视角数和断点。硬约束 SHALL 检查全窗，未核验样本误计为零。

#### Scenario: 换轨存在未绑定竞争者

- **WHEN** 两个视角都不能唯一连回锚点
- **THEN** 保留该样本与更早样本并标为 unverified_pre_anchor，禁止指标和身份覆盖使用
- **AND** 锚后疑似断点只报告

