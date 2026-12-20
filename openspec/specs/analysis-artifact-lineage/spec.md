# analysis-artifact-lineage Specification

## Purpose

定义可跨任务复用的不可变分析产物、计算缓存、输入血缘与引用生命周期，确保内容完整性、存储可用性和受控访问可以独立核验。

## Requirements

### Requirement: 产物引用与清单保持任务独立
系统 SHALL 分离轻量 ArtifactRef、不可变 ArtifactManifest 与 Job 的使用绑定。Manifest MUST 记录类型/schema、来源、机位、计算/输出范围、采样、生产者、模型/参数、输入、所消费上下文、坐标/单位、质量和内容摘要。created_by_job_id 只能作为来源记录，不得作为业务身份。

#### Scenario: 跨任务使用姿态
- **WHEN** Job B 复用 Job A 生产的姿态
- **THEN** 系统 SHALL 保留原 artifact_id 和不可变内容
- **AND** B 的运行信息 SHALL 通过绑定表达，而不覆盖原 payload 的归属字段

### Requirement: 缓存键限定为实际计算输入
cache_key SHALL 由实现/输出版本、来源身份、机位、采样与初始化、计算范围、输出选择、实际输入、有效模型/参数及所消费上下文产生。job_id、路径、报告样式和未消费上下文 MUST NOT 参与。content_sha256 MUST 与计算键分开，分别表达物理完整性与计算身份。

#### Scenario: 修改比分
- **WHEN** 只修改名册或比分，纯图像 ball.detect 不消费这些字段
- **THEN** 球检测缓存 SHALL 保持命中
- **AND** 消费相关快照的语义消费者 SHALL 使用新的身份

#### Scenario: 修改模型或采样
- **WHEN** 权重内容、有效参数、采样相位或已消费的同步/标定变化
- **THEN** 受影响产物 SHALL 使用不同缓存键
- **AND** 无依赖的分支 SHALL 保持原缓存身份

#### Scenario: 相同计算范围但输出不同
- **WHEN** 两个请求具有相同上下文范围但正式输出范围或选择规则不同
- **THEN** resolver SHALL 区分输出身份或提供显式可审计的选取绑定
- **AND** SHALL NOT 将不同的裁剪 payload 当作完全相同产物

### Requirement: 缓存指针与不可变产物版本分离
系统 SHALL 允许同一计算键在损坏恢复或重新生产后关联新 artifact_id。当前可用结果的唯一性 SHALL 由独立缓存条目/指针管理，而不是禁止同键历史产物存在；旧版本、失效原因和历史引用 MUST 保留。

#### Scenario: 同键损坏后重建
- **WHEN** A 的物理内容校验失败，使用相同计算合同重新生产 B
- **THEN** A SHALL 标记完整性不可用，B SHALL 获得新 artifact_id，缓存指针 SHALL 可转向 B
- **AND** 已固定 A 的历史引用 SHALL 不被静默改成 B

#### Scenario: 两个生产者同时发布
- **WHEN** 两个有效尝试计算相同缓存键
- **THEN** 系统 SHALL 原子选择一个可用缓存指针
- **AND** SHALL NOT 覆盖任何已经发布的产物内容或让消费者看到半成品

### Requirement: 引用生命周期覆盖血缘和媒体来源
删除 Job SHALL 解除其引用，不得删除其他 Job、固定输入或仍存活下游产物依赖的上游证据及来源媒体。物理回收 MUST 先确认没有直接、血缘或活动发布引用，并满足明确保留策略。v1 默认 SHALL 保守保留共享产物，自动 GC 不作为必交付功能。

#### Scenario: 直接消费者删除
- **WHEN** A 被 Job-1 与 Job-2 使用，Job-1 被删除
- **THEN** A SHALL 仍能被 Job-2 读取

#### Scenario: 仅有间接引用
- **WHEN** 存活的语义产物引用姿态产物，而姿态不再被 Job 直接引用
- **THEN** 系统 SHALL 保留姿态及关联证据
- **AND** SHALL NOT 仅因直接引用数为零而回收

### Requirement: 完整性和存储可用性分别核验
缓存命中 SHALL 验证已发布状态、schema/输入兼容、内容完整性及位置可读性。存储离线 MUST 与计算质量不足或内容损坏区分；恢复存储不应自动改变计算身份。相关产物不得静默改道本地盘冒充原共享结果。

#### Scenario: 外接盘离线
- **WHEN** 索引存在但产物位于未挂载卷
- **THEN** resolver SHALL 返回 location_unavailable 及逻辑位置
- **AND** SHALL NOT 将其报告为 cache_hit 或直接认定算法失败

#### Scenario: 无候选结果复用
- **WHEN** 检测正常完成、结构完整且没有候选
- **THEN** no_candidates 产物 SHALL 能命中缓存
- **AND** SHALL NOT 因没有检测点而反复重算

### Requirement: 持久化清单通过受控逻辑引用访问
系统 SHALL 提供按 artifact_id 和 Job 查询的只读清单/内容入口，限定在受控产物存储及引用范围内。公共响应 MUST NOT 暴露绝对路径或允许调用方指定任意文件。

#### Scenario: 读取共享产物
- **WHEN** CLI 或 API 读取 Job 使用的 ArtifactRef
- **THEN** 系统 SHALL 返回类型、版本、来源、窗口、质量与可用性
- **AND** SHALL 通过逻辑定位解析其内容

### Requirement: 新建任务的产物位置来自可信持久化关系

新建任务的专属产物读写 SHALL 使用服务端生成、与 Job ID 和规范化业务来源绑定的可信位置关系。定位按核验后的 CaptureTake、RecordingSession、任务级位置解析，只有上一层合法缺省时才可尝试下一层。Worker 与读取端 MUST 在进程重启后从持久化记录恢复同一受控位置。Modular 共享计算节点的产物 SHALL 仍由既有清单和位置注册表定位。

#### Scenario: Take 位置可用时优先使用

- **WHEN** CaptureTake 与 RecordingSession 都具有可用的可信产物位置
- **THEN** 系统 SHALL 使用 CaptureTake 关联的位置
- **AND** MUST NOT 使用请求 metadata 中的路径

#### Scenario: Take 位置缺失时使用 Session 位置

- **WHEN** CaptureTake 没有持久化位置而 RecordingSession 有可用位置
- **THEN** 系统 SHALL 使用 RecordingSession 的持久化位置

#### Scenario: 合法 session-only 录制定位

- **WHEN** 服务端已确认该 Session 与 Video 归属且无 Take，Session 有可核验的持久化位置
- **THEN** 该任务 SHALL 使用 Session 持久化位置，内部定位 SHALL 绑定该 Session、Video 和 Job ID

#### Scenario: Take 与 Session 位置缺失时使用任务级可信位置

- **WHEN** CaptureTake 与 RecordingSession 均没有位置，但任务存在独立于请求 metadata 的可信持久化位置
- **THEN** 系统 SHALL 使用该任务级位置
- **AND** Worker 重启后仍 SHALL 能解析到该位置

#### Scenario: Worker 重启后恢复位置

- **WHEN** 任务创建后 Worker 重启，进程内上下文不再存在
- **THEN** 系统 SHALL 仅凭可信持久化关系恢复产物位置

### Requirement: 任务级可信定位经持久化与状态更新保持

存储服务 SHALL 在新建 Job 的写入点按服务端可信登记与 Job ID 创建内部可信定位记录，使用受控存储标识及相对位置键，并与同一内部 Job 记录内的核验来源绑定。Worker 与产物读取端 MUST 能恢复并校验此位置；状态变更和再保存 MUST 保持该定位；公共响应 SHALL 仅投影既有可用性及受控逻辑引用。

#### Scenario: 新任务可信定位写入及状态往返

- **WHEN** Legacy 或 Modular 新建 Job 使用可信位置，随后被重新读取并经历 Worker claim、运行、失败或取消与重启
- **THEN** 系统 SHALL 从原 Job 的内部持久化记录恢复相同的可信定位及来源绑定
- **AND** 公共响应 MUST NOT 包含内部记录或绝对路径

#### Scenario: 位置键只在受控根内解析

- **WHEN** 解析任务位置时发现存储标识不受控、绑定与该 Job 不符、相对键越界或符号链接跳出该根
- **THEN** 系统 SHALL 报告位置不可用，不得读写目标或尝试低优先级位置

### Requirement: 客户端路径不得获得产物定位信任

系统 MUST NOT 使用请求提供的路径定位、创建或回退分析产物目录。客户端路径字段可作为既有输入签名的兼容数据，但 MUST NOT 被复制为服务端可信位置、经持久化获得信任，或从公开产物响应回显。

#### Scenario: HTTP metadata 提供伪造路径

- **WHEN** HTTP 请求在 `metadata.session_dir` 中提供其他目录
- **THEN** 来源判定与产物定位 MUST 不受该值影响
- **AND** 系统 MUST NOT 在该目录读取、写入或创建产物

### Requirement: 存储不可用与历史产物读取保持可区分

系统 SHALL 区分位置未配置、已配置且可访问、已配置但离线、无效或不可信。离线与不可信 SHALL 关闭新任务该定位并报告不可用。已有历史产物 SHALL 通过既有受控逻辑引用、经核验的 Take 或服务器维护的任务产物命名空间读取；已有实际发布的历史降级产物可继续按其显式降级状态读取。

#### Scenario: 已登记外接卷离线

- **WHEN** 被选中的可信产物位置指向未挂载或不可读的外接卷
- **THEN** 系统 SHALL 返回 `location_unavailable`
- **AND** MUST NOT 回退到 Session、任务的低优先级路径或本地目录

#### Scenario: 重启后根目录存在但卷身份不可证

- **WHEN** 可信位置对应的外接卷未实际挂载、挂载点被另一卷占用，或原登记根已改变
- **THEN** Worker 与读取端 SHALL 在创建任何目录或打开产物前核验原持久化根绑定和卷身份
- **AND** 无法验证原卷时 MUST 返回 `location_unavailable` 并保留原位置

#### Scenario: 没有可信持久化位置

- **WHEN** CaptureTake、RecordingSession 和任务级可信持久化位置均不可用
- **THEN** 系统 SHALL 返回 `location_unavailable`
- **AND** MUST NOT 从客户端路径推测或创建替代目录

#### Scenario: 历史任务继续使用原有读取路径

- **WHEN** 用户读取迁移前已存在的任务产物
- **THEN** 系统 SHALL 保持原有 Job ID 与受控读取路径
- **AND** MUST NOT 将历史 `metadata.session_dir` 升格为可信产物位置

#### Scenario: 回滚后既有历史产物仍可读取

- **WHEN** 恢复读取旧格式任务的版本，并读取变更前已发布的合法历史产物
- **THEN** 系统 SHALL 仍可通过原有 Job ID 与兼容的受控逻辑引用访问该产物
- **AND** 此变更 MUST NOT 迁移、覆盖原有历史产物路径或改变历史 Job ID

#### Scenario: 回滚时仍受控读取新定位所指产物

- **WHEN** 已有新任务的产物只能从新内部定位记录恢复，且计划回退 Worker 或 API
- **THEN** 系统 SHALL 在回退前确认新 Worker 已完成或停止此类任务，并保留可读取该位置记录的兼容产物读取路径；无法保留时 MUST 延迟会中断此类产物访问的回退
- **AND** MUST NOT 以客户端路径或无绑定的本地目录代替既有产物位置
- **AND** 尚不能保留内部字段的旧 Worker、API 和维护进程 MUST NOT 更新依赖新定位的 Job。
