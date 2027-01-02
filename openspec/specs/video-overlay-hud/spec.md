# video-overlay-hud Specification

## Purpose

定义视频叠加 HUD：比例正确且视频友好的球场 HUD 与球员轨迹、可解释的速度摘要、球的图像轨迹/平面投影/弹跳候选、图层独立控制与按 evidence_type 区分的样式、小地图方向与拍摄方向一致，以及渲染器消费 display_state 作为几何展示权威。
## Requirements
### Requirement: 比例正确且视频友好的球场 HUD

系统 SHALL 在真实视频分析播放区域内提供半透明、可读且不遮挡主要视频内容的空间 HUD。空间 HUD SHALL 同时支持俯视球场 HUD 和基于当前机位真实标定的主视频投影层：俯视 HUD 使用标准匹克球场几何保持 20×44 英尺的纵横比，正式球场 SHALL 比 tracking bounds 更突出；主视频投影层 SHALL 使用当前视频的同一 `viewBox` 对齐真实画面。俯视 HUD SHALL 默认收起，仅在用户主动展开时显示；主视频球场与球网投影 SHALL 由独立图层控制，且不遮挡底部播放控件。

#### Scenario: 桌面视频显示 HUD

- **WHEN** 用户打开包含球员投影轨迹的真实分析视频
- **THEN** 播放控制栏显示球场地图按钮；展开后地图位于画面右侧，正式球场线、球网、厨房区和边界图例清晰可辨，且 HUD 不覆盖底部播放控件
- **AND** 若当前机位标定资产可用，主视频可显示与画面重合的球场/球网投影层

#### Scenario: 窄屏视频显示 HUD

- **WHEN** 用户在窄屏设备上打开真实分析视频
- **THEN** HUD 缩放或调整位置以保持球场比例，并且不与视频时间、播放按钮或图层控制发生重叠
- **AND** 主视频投影 SHALL 随视频 `preserveAspectRatio` 保持对齐

#### Scenario: HUD 默认收起

- **WHEN** 用户打开真实分析视频且尚未主动展开球场 HUD
- **THEN** 控制栏只显示地图展开按钮，不显示完整俯视球场 HUD，避免遮挡视频与播放控件
- **AND** 主视频投影层是否显示由球场/球网投影开关独立决定

#### Scenario: 用户展开 HUD 后再次收起

- **WHEN** 用户点击地图展开按钮显示 HUD，再次点击同一按钮
- **THEN** HUD 收起，只保留展开按钮，且视频播放状态与图层状态保持不变

#### Scenario: HUD 不显示 tracking bounds

- **WHEN** 当前设置关闭边界诊断或没有有效越界点
- **THEN** HUD 仍显示正式球场，不因隐藏 tracking bounds 而改变正式球场的比例或位置

#### Scenario: 主视频标定资产不可用

- **WHEN** 当前 view 缺少有效的 court calibration 或球网人工标注
- **THEN** 对应的主视频投影层 SHALL 隐藏并显示可解释的不可用状态
- **AND** 俯视 HUD、人物框、骨架、球点、球路和播放控件 SHALL 继续按各自资产状态工作

#### Scenario: 地图随画面高度缩放

- **WHEN** 用户在任意画面尺寸或全屏下展开地图
- **THEN** 地图尺寸和其中文字 SHALL 按画面高度等比缩放，并 SHALL NOT 超出画面或遮挡全屏按钮
- **AND** 用户 SHALL 能选择小、中、大三档，选择在下次打开时保留

### Requirement: 同步显示球员移动轨迹

系统 SHALL 按视频当前播放时间显示稳定球员身份的当前位置和时间尾迹。每名球员 SHALL 使用稳定的视觉颜色和 `P1` 至 `P4` 标签；视频人物框、小地图球员点与小地图球员尾迹对同一 canonical `player_id` MUST 使用相同的 identity hue，且颜色不得依赖当前排序、可见人数、局部 track ID、render slot 或 evidence 来源。尾迹 SHALL 表达时间方向，当前位置 SHALL 具有明显的焦点标记，且相邻轨迹点存在足够时间缺口或位移超过断线阈值时 MUST 断线。

#### Scenario: 四名球员轨迹可用

- **WHEN** 当前时间窗口包含四名稳定球员的有效 `court_point`
- **THEN** HUD 显示四条相互可区分的球员尾迹、当前位置和身份标签，不显示原始 detector `track_id`

#### Scenario: 视频与小地图身份颜色一致

- **WHEN** 同一 canonical `Player_1` 至 `Player_4` 同时显示在视频人物框和小地图中
- **THEN** 该球员在两处 SHALL 使用相同 identity hue
- **AND** 某名其他球员暂时缺失、排序变化或切换 evidence type 时，其余球员颜色 SHALL 保持不变

#### Scenario: 球员轨迹存在缺口

- **WHEN** 同一球员相邻有效点之间的 timestamp 差超过轨迹连接阈值
- **THEN** HUD 将轨迹拆成多个片段，不绘制跨越缺口的直线，并保留最近有效位置的状态

#### Scenario: 球员轨迹存在大位移跳变

- **WHEN** 同一球员相邻有效点的球场位移超过断线阈值（默认 6 英尺，可配置）
- **THEN** HUD 将轨迹拆成多个片段，不绘制跨越跳变的直线，避免出现连接两个不相关位置的虚假连线

#### Scenario: 当前窗口没有球员点

- **WHEN** 当前播放时间附近没有任何有效球员投影点
- **THEN** HUD 隐藏过期当前位置，显示“当前时间无有效球员投影”或等价降级状态，不显示静态模拟球员

### Requirement: 显示可解释的球员速度摘要

系统 SHALL 在存在足够连续球员坐标和可确认坐标单位时计算并显示最近约 1 秒的平均移动速度，不得显示球员移动方向指示。同一时刻的重复坐标 SHALL 只计一次，逐帧定位抖动 SHALL NOT 被放大为速度。速度单位 SHALL 与输入 coordinate metadata 一致；无法确认单位或点数不足时，系统 SHALL 明确显示速度不可用。

#### Scenario: 球员速度可计算

- **WHEN** 某球员在短时间窗口内存在至少两个连续有效球场坐标，且坐标单位可确认
- **THEN** HUD 在摘要区域显示带单位的速度值，且不在球员当前位置渲染方向箭头

#### Scenario: 速度单位不可确认

- **WHEN** 球员轨迹存在但 artifact 没有可确认的坐标单位
- **THEN** HUD 不把英尺或像素误标为米每秒，并显示“速度不可用”或等价状态

#### Scenario: 球员短暂缺失

- **WHEN** 某名球员出现过但当前没有足够的新坐标
- **THEN** 该球员的行 SHALL 保留在原位并显示“看不到”，其他球员的行 SHALL NOT 移动

#### Scenario: 数值刷新频率

- **WHEN** 视频正在播放
- **THEN** 速度数值 SHALL 每秒最多刷新 2 次

### Requirement: 显示球的图像轨迹、平面投影和弹跳候选

系统 SHALL 将球轨迹按空间语义分层显示：视频主画面使用当前展示机位的 `image_xy` 表达图像中的球路，小地图使用同一 canonical tick 下的 `court_xy` 或展示合格重建 segment 的 canonical court-space 坐标表达球场平面投影；弹跳候选 SHALL 使用独立 marker。重建球路存在且具备可展示 court-space 样本时，小地图 SHALL 优先使用该重建球路；重建球路不可用或无可展示 court-space 样本时，系统 SHALL 保留旧 `BallTrajectoryArtifact` 的有效 `court_xy` 回退。系统 SHALL 区分检测点、插值点和低置信度候选的视觉强度或线型，并不得将 image-space 坐标当作小地图场地坐标。

#### Scenario: 旧球轨迹可用

- **WHEN** 当前真实任务包含带有效 `image_xy` 和 `court_xy` 的旧球轨迹样本，且没有可展示的重建球路
- **THEN** 视频中显示高对比度渐隐球路和当前球点，小地图中显示可同步的球场平面投影，并在状态摘要中显示球层可用

#### Scenario: 重建球路可用

- **WHEN** 当前真实任务包含通过展示资格检查的重建球路 segment，且该 segment 有当前 canonical tick 可用的 court-space 样本
- **THEN** 视频 SHALL 使用当前展示机位的 image-space 路径
- **AND** 小地图 SHALL 在同一 tick 使用该 segment 的 canonical court-space 路径
- **AND** 小地图不得因旧 `BallTrajectoryArtifact` 缺失而隐藏该球路

#### Scenario: 球轨迹存在长缺口

- **WHEN** 相邻球样本之间存在超过连接阈值的时间缺口
- **THEN** 视频和小地图均断开轨迹段，不用直线伪造缺失期间的球路

#### Scenario: 球样本为插值点

- **WHEN** 球轨迹样本标记为 `interpolated`
- **THEN** 该段以较低透明度、虚线或等价方式显示，并且不被标记为直接检测结果

#### Scenario: 弹跳候选接近当前时间

- **WHEN** 弹跳候选的 timestamp 在当前播放时间窗口内
- **THEN** 视频和小地图显示独立的弹跳 marker，并提供候选置信度或候选状态，而不把候选描述为已确认击球或得分事件

#### Scenario: 用户查看空中球路

- **WHEN** 用户打开球路显示且当前 artifact 只有二维图像坐标或球场平面坐标
- **THEN** 系统显示“视觉估算球路”或等价说明，不宣称真实飞行高度、三维球速或过网高度已被测量

### Requirement: 独立控制视频分析图层

系统 SHALL 为人框、骨架、球点、球路和弹跳候选提供独立的显示/隐藏控制。控制 SHALL 暴露当前状态、在对应 artifact 不可用时禁用或说明原因，且切换图层不得改变视频播放位置或其他图层的数据状态。

#### Scenario: 用户隐藏球员骨架

- **WHEN** 用户关闭骨架图层
- **THEN** 视频隐藏骨架关节和连线，但保持人框、球员 HUD、球轨迹、播放和小地图状态不变

#### Scenario: 用户只查看球路

- **WHEN** 用户关闭人框、骨架和弹跳候选并保留球点与球路
- **THEN** 视频只显示球相关图层，小地图仍按照球路开关显示球的平面投影

#### Scenario: 球 artifact 不可用

- **WHEN** 当前任务没有球轨迹、球轨迹加载失败或状态为 unavailable/no-candidates
- **THEN** 球点、球路控制显示不可用原因，系统不显示 demo 球或静态模拟球路

### Requirement: HUD 状态和真实数据来源清晰

系统 SHALL 在播放控制栏显示当前视频时间，并在说明面板中显示各图层的状态与原因。画面上 SHALL NOT 常驻显示可见球员数、球层状态或候选数量等技术信息；图层加载失败时 SHALL 在控制栏附近给出提示。所有可见轨迹和 marker SHALL 来自当前真实 job artifact；loading、failed、unavailable 和 no-candidates SHALL 使用不同或可理解的状态文案。

#### Scenario: 真实任务图层正在加载

- **WHEN** 视频已可播放但球员、球或弹跳 artifact 仍在加载
- **THEN** 视频播放和已可用图层保持交互，对应图层的开关不可用并可查看原因，说明面板显示该图层加载中

#### Scenario: 真实任务图层加载失败

- **WHEN** 某一 artifact 请求失败
- **THEN** 系统提示该图层失败原因并保留其他成功加载的图层，不将整个视频区域替换成全页错误状态

#### Scenario: 当前状态仅有候选数据

- **WHEN** 任务存在弹跳候选或球轨迹但尚未实现完整击球、回合或得分语义
- **THEN** 说明面板使用“候选”“估算”或等价措辞，不把候选提升为已确认比赛事件

### Requirement: 高帧率播放期间保持可用性能

系统 SHALL 使用现有视频帧时间同步机制更新 HUD，并 SHALL 只处理当前时间窗口内的轨迹数据。轨迹渲染 SHALL 对单条轨迹和球路设置最大绘制点数或稳定降采样上限，避免完整 artifact 在每个视频帧被重复排序和重建。

#### Scenario: 60 FPS 视频播放

- **WHEN** 用户播放 60 FPS 或等价高帧率真实视频
- **THEN** HUD 跟随视频帧时间更新当前位置和球点，不依赖低频 `timeupdate` 才刷新

#### Scenario: 长视频轨迹点很多

- **WHEN** 任务 artifact 包含数万条球员或球轨迹点
- **THEN** HUD 只筛选当前时间窗口并使用稳定降采样，播放控件和视频画面仍保持可交互

### Requirement: 小地图球场方向与视频拍摄方向一致

小地图 SHALL 按视频拍摄方向渲染球场：近端（摄像头/我方）底线在底部、远端（对方）底线在顶部，球网居中。球员点的球场投影位置 SHALL 与其在视频中的左右/近远方向一致。

#### Scenario: 近端球员显示在小地图底部

- **WHEN** 视频中的球员位于近端底线（画面下方、摄像头侧），且其 `court_point` 的 y 值接近球场远端坐标
- **THEN** 该球员的小地图点显示在底部（近端底线一侧），与视频位置方向一致

#### Scenario: 小地图方向与详情页场地图一致

- **WHEN** 同一名球员同时出现在小地图与轨迹详情页的场地图中
- **THEN** 两处渲染的近/远方向一致，不出现"小地图在顶部、详情页在底部"的矛盾

### Requirement: 滞后球员点位显示停滞状态

小地图 SHALL 对落后于当前视频播放时间超过新鲜度阈值的球员点显示停滞/丢失状态，不得将其标记为"当前位置"。停滞球员 SHALL 降低透明度并去除当前位置光晕，摘要区域 SHALL 显示停滞或丢失标记。

#### Scenario: 球员数据短时间未更新

- **WHEN** 某球员最近有效点的 timestamp 落后当前播放时间超过新鲜度阈值（默认 0.5 秒）
- **THEN** 小地图将该球员标记为停滞，降低透明度、去掉当前位置光晕，并在摘要中显示丢失标记

#### Scenario: 球员数据恢复正常更新

- **WHEN** 停滞球员随后出现新的有效点且其 timestamp 回到当前播放时间附近
- **THEN** 小地图恢复该球员的当前位置显示

### Requirement: 叠加样式按 evidence_type 区分

视频叠加层的展示职责 SHALL 分三层：`player_id` 决定 identity hue（同一 Player 跨 evidence 恒定的主色，MUST NOT 因证据来源如 Cam2 辅助/投影/预测而改变）；`display_state` 决定 geometry topology（BOX / POINT / HIDDEN）；`evidence_type` 决定 provenance style（real / assisted / projected / predicted 的实线 / 虚线 / 透明度 / badge），MUST NOT 改变 identity hue。`evidence_type` 为 `base_observed` / `guided_observed` / `refined_observed` SHALL 用实线真实检测框；`cross_view_projected` SHALL 用虚线或半透明框（携带协同补全语义）；`predicted_only` SHALL 用淡化 footpoint / identity badge / uncertainty halo。synthetic 证据 SHALL NOT 借助颜色伪装为真实检测实线框。

#### Scenario: 真实观测实线

- **WHEN** `evidence_type` 为 `base_observed` / `guided_observed` / `refined_observed`
- **THEN** 叠加层 SHALL 以实线渲染该球员的 bbox
- **AND** SHALL 使用与身份一致的颜色

#### Scenario: 协同补全虚线

- **WHEN** `evidence_type` 为 `cross_view_projected`
- **THEN** 叠加层 SHALL 以虚线或半透明样式渲染
- **AND** SHALL 保持该球员身份颜色不变

#### Scenario: 预测仅光圈

- **WHEN** `evidence_type` 为 `predicted_only`
- **THEN** 叠加层 SHALL 以淡化 footpoint / identity badge / uncertainty halo 渲染
- **AND** SHALL NOT 渲染为实线检测框

#### Scenario: 身份色跨证据恒定

- **WHEN** 同一 `Player_N` 在 `base_observed` / `guided_observed` / `refined_observed` / `cross_view_projected` / `predicted_only` 之间切换
- **THEN** 人物主色 SHALL 保持身份色不变（`identity_color_switch_count` SHALL 为 0）
- **AND** evidence source SHALL 通过线型 / 透明度 / badge 表达

### Requirement: fused overlay 播放时间解析

播放时间解析 SHALL 按 canonical `player_id`（而非本地 `track_id`）对 fused overlay 帧做前后帧插值；SHALL 支持 gap 语义：短 gap 合法插值，超过 `max_overlay_gap` SHALL 禁止跨 gap 插值；`predicted_only` 超过 TTL SHALL 立即隐藏。

#### Scenario: 按 player_id 稳定插值

- **WHEN** 播放时间位于两帧之间且同一 `player_id` 在两帧均存在
- **THEN** 叠加层 SHALL 按时间比例插值该球员 bbox / footpoint

#### Scenario: 跨 gap 禁止插值

- **WHEN** 相邻两帧间隔超过 `max_overlay_gap`
- **THEN** 叠加层 SHALL NOT 在两帧之间插值球员

#### Scenario: 预测超 TTL 隐藏

- **WHEN** `predicted_only` 球员的预测持续超过 TTL
- **THEN** 该球员 SHALL 从叠加层消失

### Requirement: view_scale_profiled 与 stale 淡化样式

视频叠加 HUD SHALL 支持 `bbox_source=view_scale_profiled` 的展示语义：以虚线框呈现（与 `last_good_bbox_reanchored` 的跨摄补全虚线族一致，可按来源微调透明度/标签），MUST NOT 伪装为真实 YOLO 检测实线框。前端 SHALL 在 `bbox_stale=true` 时淡化 bbox（如降低透明度/加"陈旧"标记），淡化程度 SHALL 基于后端提供的 `bbox_age_ms`（MUST NOT 前端自行估算）。`display_state` 存在时 SHALL 用于视觉语义（如 `REAL_BOX` 实线、`PROJECTED_BOX` 虚线、`PROJECTED_POINT` 光圈）。

#### Scenario: scale profile 虚线框

- **WHEN** overlay entity 的 `bbox_source == "view_scale_profiled"`
- **THEN** 前端 SHALL 以虚线框渲染
- **AND** 可显示来源标签（如"尺度投影"）区分于真实检测

#### Scenario: stale bbox 淡化

- **WHEN** overlay entity 的 `bbox_stale == true` 且存在 `bbox_age_ms`
- **THEN** 前端 SHALL 淡化该 bbox
- **AND** 淡化程度 SHALL 基于 `bbox_age_ms`（不自行估算）

#### Scenario: 旧枚举兼容

- **WHEN** overlay entity 的 `bbox_source` 为既有值（`last_good_bbox_reanchored` / `none`）或缺失，或 `display_state/bbox_stale/bbox_age_ms` 缺失
- **THEN** 前端 SHALL 按既有样式渲染
- **AND** SHALL NOT 因新枚举值或新字段缺失破坏解析

### Requirement: Renderer 消费 display_state 作为几何展示权威

前端人物 Overlay renderer SHALL 将 `display_state`（`REAL_BOX / ASSISTED_BOX / PROJECTED_BOX / PROJECTED_POINT / PREDICTED_POINT / HIDDEN`）作为人物几何形态（BOX / POINT / HIDDEN）的权威输入，MUST NOT 仅依赖 `evidence_type` 判断框 / 点 / 隐藏。`display_state` 存在时 SHALL 优先于 `evidence_type` 决定 geometry topology；`evidence_type` 仅决定 provenance style，MUST NOT 改变 identity hue。

#### Scenario: display_state 覆盖几何形态

- **WHEN** overlay entity 的 `display_state` 为 `PROJECTED_BOX`（真实 bbox 丢失后经迟滞降级，复用最后可靠 presentation box geometry），而同一 tick 的 `evidence_type` 为 `cross_view_projected`
- **THEN** renderer SHALL 按 `display_state` 渲染为 BOX 形态
- **AND** SHALL 按 `evidence_type` 以虚线 / 透明度表达 provenance

#### Scenario: display_state HIDDEN 不渲染

- **WHEN** overlay entity 的 `display_state` 为 `HIDDEN`
- **THEN** renderer SHALL 不渲染该球员

#### Scenario: 旧产物缺失 display_state 兼容

- **WHEN** 历史 fused overlay entity 缺失 `display_state`
- **THEN** renderer SHALL 按既有逻辑推导 legacy display_state（由 `evidence_type + bbox + footpoint` 得出）
- **AND** SHALL NOT 因字段缺失破坏解析

### Requirement: 展示几何状态与证据来源正交

Renderer MUST 使用 `display_state` 决定 BOX / POINT / HIDDEN topology，并使用 `evidence_type` 表达 provenance；两者 MUST NOT 相互重写。`player_id` SHALL 是 identity hue 的唯一 authority。`REAL_BOX` / `ASSISTED_BOX` SHALL 仅在当前 tick 存在对应真实 target-view bbox 时才为合法状态；当真实 bbox 丢失但仍有合法 presentation box 时，`display_state` SHALL 立即降级为 `PROJECTED_BOX`（复用最后可靠 presentation geometry），MUST NOT 继续输出 `REAL_BOX`。

#### Scenario: 真实 bbox 缺失不得保留 REAL_BOX

- **WHEN** `base_observed` 真实 bbox 在当前 tick 丢失，但有 donor / global projected evidence
- **THEN** `display_state` SHALL 立即变为 `PROJECTED_BOX`（复用最后可靠 presentation geometry）
- **AND** SHALL NOT 输出 `REAL_BOX`（`REAL_BOX` 仅表示当前存在真实 bbox）

#### Scenario: 三通道正交

- **WHEN** renderer 渲染一个 overlay entity
- **THEN** `player_id` SHALL 决定 identity hue、`display_state` SHALL 决定 topology、`evidence_type` SHALL 决定 provenance style
- **AND** 三者 MUST NOT 相互重写

### Requirement: 播放控制不遮挡画面

普通模式下，机位、图层开关和播放控制 SHALL 位于视频画面之外。全屏模式下，控制栏 SHALL 浮在画面上下两侧，并在播放中没有操作时自动隐藏。

#### Scenario: 普通模式

- **WHEN** 用户在非全屏状态观看视频
- **THEN** 机位与图层开关位于画面上方，进度条与播放控制位于画面下方

#### Scenario: 图层开关使用图标

- **WHEN** 用户查看图层开关
- **THEN** 每个开关 SHALL 只显示可互相区分的图标，开启与关闭状态外观不同
- **AND** 鼠标悬停或键盘聚焦时 SHALL 显示图层名称

#### Scenario: 全屏自动隐藏

- **WHEN** 全屏播放中约 3 秒没有鼠标、触摸或键盘操作，且鼠标没有停在控制栏上
- **THEN** 控制栏 SHALL 隐藏
- **AND** 移动鼠标、触摸、按键或暂停后 SHALL 立即重新出现

### Requirement: 回合间歇不显示球层

存在正式回合切分时，系统 SHALL 只在回合内及其前 0.5 秒、后 1 秒的余量内显示球、球路和落点，且该规则 SHALL 同时作用于视频和小地图，MUST NOT 修改分析数据或回合边界。

#### Scenario: 播放头处于回合间歇

- **WHEN** 播放头不在任何回合及其余量内
- **THEN** 视频和小地图 SHALL 隐藏球、球路和落点，小地图显示“回合间歇”
- **AND** 球员位置与尾迹 SHALL 保持显示

#### Scenario: 切分碎片

- **WHEN** 某个回合短于 1 秒且其中没有击球
- **THEN** 系统 SHALL NOT 因该回合显示球层

#### Scenario: 没有正式回合切分

- **WHEN** 当前任务没有可用的正式回合切分
- **THEN** 球层 SHALL 按原有规则显示

