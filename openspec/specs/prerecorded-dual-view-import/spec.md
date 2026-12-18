# prerecorded-dual-view-import Specification

## Purpose
把本机已有的 A/B 两路预录比赛视频经网页导入为系统内的一场双摄素材：复用 FieldSession、CaptureTake、CaptureTrack 与 registered video，显式标明导入来源并保证幂等，原始文件保持只读，导入后可进入现有的双摄同步与分析流程。

## Requirements

### Requirement: 两路源文件选择

系统 SHALL 在导入页为 A 机位（cam_1，参考机位）和 B 机位（cam_2）分别提供本机原生文件选择，并接受粘贴的本机绝对路径；页面 SHALL 允许在导入前交换两路。后端 SHALL 只接受本机可读的常规视频文件路径。

#### Scenario: 选择两路文件
- **WHEN** 用户分别为 A、B 机位选择本机视频文件
- **THEN** 页面 SHALL 显示每路的文件名、绝对路径和大小
- **AND** 页面 SHALL 提供交换 A/B 的操作，交换后两路信息与预检结果随之对调

#### Scenario: 原生选择框不可用
- **WHEN** 当前系统无法打开原生文件选择框
- **THEN** 页面 SHALL 提示改为粘贴绝对路径
- **AND** 粘贴的路径 SHALL 经过与选择框相同的校验

#### Scenario: 路径无效
- **WHEN** 某一路路径不存在、不是常规文件、不可读或不是视频
- **THEN** 预检 SHALL 返回该路的具体错误
- **AND** 系统 SHALL NOT 创建任何业务记录或目标文件

### Requirement: 原始文件只读

导入的预检、执行、失败清理和删除 MUST NOT 修改、移动、重命名或删除源文件，也 MUST NOT 在源文件所在目录写入任何文件，包括 poster、PTS sidecar 和临时文件。

#### Scenario: 导入前后源文件不变
- **WHEN** 一次导入成功、失败或被取消
- **THEN** 两个源文件的内容摘要、大小和修改时间 SHALL 与导入前一致
- **AND** 源文件所在目录的文件列表 SHALL 与导入前一致

#### Scenario: 删除导入素材不触碰源文件
- **WHEN** 用户删除一条导入素材
- **THEN** 系统 SHALL 只删除该素材在受管目录中的文件和系统记录
- **AND** 源文件 SHALL 保持存在且内容不变

### Requirement: 导入前只读预检

系统 SHALL 在导入前对两路文件执行只读预检，返回每路的容器、视频编码、分辨率、帧率、时长、是否含音频，以及阻断错误和提醒。预检 MUST NOT 写入数据库、视频登记或目标目录。存在阻断错误时，系统 SHALL NOT 允许开始导入。

#### Scenario: 两路正常
- **WHEN** 两路都是含视频流、时长可读的不同视频，且保存位置空间足够
- **THEN** 预检 SHALL 返回可导入
- **AND** SHALL 返回本次导入的导入键和两路媒体摘要

#### Scenario: A 与 B 是同一段视频
- **WHEN** 两路路径指向同一文件，或两路内容指纹相同
- **THEN** 预检 SHALL 返回阻断错误「A、B 机位不能是同一段视频」

#### Scenario: 缺少视频流或时长不可读
- **WHEN** 某一路没有视频流或无法读取时长
- **THEN** 预检 SHALL 返回该路的阻断错误

#### Scenario: 保存位置空间不足
- **WHEN** 保存位置所在卷的可用空间小于两路文件大小之和加 1 GiB 保留空间
- **THEN** 预检 SHALL 返回阻断错误并提示更换保存位置

#### Scenario: 两路时长或规格不一致
- **WHEN** 两路时长相差超过 10 秒且超过较长一路的 5%，或两路分辨率、帧率不同
- **THEN** 预检 SHALL 返回提醒
- **AND** SHALL 仍允许用户继续导入

#### Scenario: 编码可能影响播放或分析
- **WHEN** 某一路视频编码不是 H.264，或为可变帧率
- **THEN** 预检 SHALL 返回提醒，说明浏览器播放或分析可能受影响
- **AND** 系统 SHALL NOT 自动转码

#### Scenario: 选中的文件已是系统内录制素材
- **WHEN** 某一路路径等于一条已登记录制视频的媒体路径
- **THEN** 预检 SHALL 返回提醒并给出对应的已有素材

### Requirement: 导入键与幂等

系统 SHALL 以两路内容指纹按 cam_1、cam_2 顺序组合生成导入键，并以来源类型 `prerecorded` 加导入键作为 CaptureTake 的来源标识。同一导入键已有有效素材时，导入请求 SHALL 返回已有素材；已有进行中的任务时 SHALL 返回该任务。系统 SHALL NOT 为同一导入键产生第二套 FieldSession、CaptureTake、CaptureTrack、视频登记或媒体副本。

#### Scenario: 重复导入同一对文件
- **WHEN** 用户再次以相同机位提交已经成功导入的同一对文件
- **THEN** 系统 SHALL 返回已有素材的 take_id
- **AND** 业务记录数量和受管目录内容 SHALL 不变

#### Scenario: 同一内容来自另一路径
- **WHEN** 两路文件被拷贝到其它目录后以相同机位再次导入
- **THEN** 系统 SHALL 按内容指纹识别为同一导入并返回已有素材

#### Scenario: 并发重复提交
- **WHEN** 相同导入键的两个请求几乎同时到达
- **THEN** 系统 SHALL 只运行一个导入任务
- **AND** 两个请求 SHALL 得到同一个任务或同一条素材

#### Scenario: 机位对调后再导入
- **WHEN** 同一对文件以相反机位提交
- **THEN** 系统 SHALL 视为不同的导入键，预检 SHALL 提醒「这两段视频已按相反机位导入过」并给出已有素材
- **AND** 只有在用户明确确认后，系统才 SHALL 创建新的素材

#### Scenario: 某一路已被其它导入使用
- **WHEN** 某一路的内容指纹已出现在另一条导入素材中
- **THEN** 预检 SHALL 返回提醒并给出该素材
- **AND** SHALL NOT 阻断导入

### Requirement: 受管副本与后台导入任务

用户确认导入后，系统 SHALL 在后台任务中把两路源文件复制到所选保存位置下该 Take 的受管目录，复制时计算完整内容 SHA-256，以临时文件写入、校验大小后再原子改名。任务 SHALL 报告阶段与进度并支持取消；同一时间系统 SHALL 只运行一个导入任务。

#### Scenario: 显示导入进度
- **WHEN** 导入任务运行中
- **THEN** 导入页 SHALL 显示当前阶段（复制 A、复制 B、生成帧时间、登记）和进度
- **AND** 用户离开后重新打开导入页 SHALL 能看到该任务的当前状态

#### Scenario: 默认保存位置
- **WHEN** 用户打开导入页
- **THEN** 保存位置 SHALL 默认为上次导入使用的位置，没有记录时为系统默认录制目录
- **AND** 页面 SHALL 显示该位置所在卷的可用空间，并允许用原生目录选择框更改

#### Scenario: 已有其它导入在运行
- **WHEN** 已有一个导入任务在运行，用户又提交另一对文件
- **THEN** 系统 SHALL 拒绝新请求并说明需要等当前导入完成

### Requirement: 导入失败可恢复

导入任务失败、被取消或因后端重启而中断时，系统 SHALL 只清理本任务创建的受管目录和临时文件，SHALL NOT 留下半成品的 FieldSession、CaptureTake、CaptureTrack 或视频登记，并 SHALL 允许用户重新导入同一对文件。

#### Scenario: 复制中途失败
- **WHEN** 复制时保存位置写满，或源文件所在的盘被拔出
- **THEN** 任务 SHALL 标记为失败并给出原因
- **AND** 系统中 SHALL NOT 存在该导入键的业务记录或视频登记
- **AND** 用户 SHALL 可以重新发起导入

#### Scenario: 后端重启中断导入
- **WHEN** 后端在导入任务运行中重启
- **THEN** 启动后该任务 SHALL 标记为已中断
- **AND** 系统 SHALL 清理该任务的文件并允许重新导入

#### Scenario: 用户取消导入
- **WHEN** 用户在复制或生成帧时间阶段取消导入
- **THEN** 任务 SHALL 停止并清理本任务的文件
- **AND** 系统 SHALL NOT 创建业务记录

### Requirement: 复用现有业务对象登记

导入完成时，系统 SHALL 一次性创建：camera_setup 为 dual、状态为 completed 的 FieldSession；来源类型为 `prerecorded`、capture_mode 为 dual、状态为 completed 的 CaptureTake；cam_1（primary）和 cam_2（secondary）两个 CaptureTrack。两路副本 SHALL 登记为来源 `prerecorded_import` 的 registered video，并带 source PTS sidecar 和 poster。

#### Scenario: 导入完成后的对象
- **WHEN** 导入任务完成
- **THEN** CaptureTake SHALL 为 completed，两个 CaptureTrack 都关联各自的 registered video
- **AND** 两个 CaptureTrack 的 timing authority SHALL 为 `source_pts`
- **AND** 两路视频 SHALL 可以通过现有的视频流、帧时间和 poster 接口访问

#### Scenario: 帧时间无法提取
- **WHEN** 某一路副本无法提取有效的 source PTS
- **THEN** 导入 SHALL 失败并说明原因
- **AND** 系统 SHALL 按导入失败的规则清理，不创建业务记录

#### Scenario: 登记时与同一导入键冲突
- **WHEN** 登记时发现同一导入键已被另一个任务登记
- **THEN** 系统 SHALL 清理本任务的副本并返回已有素材

#### Scenario: 导入视频不被当作上传视频
- **WHEN** 系统列出上传视频，或执行 uploads 清理命令
- **THEN** 来源为 `prerecorded_import` 的视频 SHALL NOT 作为上传视频列出，也 SHALL NOT 被当作测试 fixture

### Requirement: 导入来源记录

导入素材的 Take 目录 SHALL 记录导入键、两路 registered video、机位与相机标识，以及每路原始文件的绝对路径、大小、修改时间、完整 SHA-256、媒体摘要和导入时间。系统 MUST NOT 为导入素材生成录制会话文件或录制时钟；camera_id SHALL 与 cam_1/cam_2 槽位分开保存。

#### Scenario: 查看导入来源
- **WHEN** 用户在素材详情中查看导入来源
- **THEN** 系统 SHALL 显示两路原始文件名与路径、导入时间和机位
- **AND** 来源记录 SHALL 与导入当时的原始文件一致

#### Scenario: 不伪装成录制
- **WHEN** 任何模块读取导入素材的来源类型
- **THEN** 来源类型 SHALL 为 `prerecorded`
- **AND** 该素材 SHALL NOT 存在同步录制会话或录制分段时间

### Requirement: 删除导入素材

系统 SHALL 允许用户删除一条导入素材：删除受管目录中的副本、sidecar、poster、同步与标定资产，以及对应的 CaptureTake、CaptureTrack、视频登记和只含该素材的 FieldSession。存在引用该素材的分析任务或分析证据时，系统 SHALL 拒绝删除并提示先删除分析结果。删除后同一对文件 SHALL 可以重新导入。

#### Scenario: 删除没有分析的导入素材
- **WHEN** 用户确认删除一条没有分析引用的导入素材
- **THEN** 系统 SHALL 删除其受管文件和系统记录
- **AND** 该素材 SHALL 从比赛库消失

#### Scenario: 已有分析结果时删除
- **WHEN** 用户删除一条仍被分析任务或分析证据引用的导入素材
- **THEN** 系统 SHALL 返回 409 并说明需要先删除分析结果
- **AND** 素材的文件和记录 SHALL 保持不变

#### Scenario: 删除后重新导入
- **WHEN** 用户删除导入素材后再次导入同一对文件
- **THEN** 系统 SHALL 创建一条新的导入素材

#### Scenario: 删除路径越界保护
- **WHEN** 某个待删除路径不在该 Take 的受管目录内
- **THEN** 系统 SHALL 跳过该路径并记录告警
