## MODIFIED Requirements

### Requirement: One-command local startup

系统 SHALL 提供单命令启动 API、独立 analysis-worker 和前端。未显式设置模型开关时 SHALL 自动判断：视觉推理依赖与人物检测权重齐全时启用模型推理，否则以基础模式启动，并用中文说明缺少的内容和受影响的功能。基础模式 SHALL 不依赖模型文件；显式启用模型时 SHALL 在启动前验证依赖及权重。API 与 Worker SHALL 使用一致分析配置。

#### Scenario: Start command launches runtime
- **WHEN** 开发者运行本地启动命令，未显式设置模型开关，且本机缺少人物检测权重或视觉推理依赖
- **THEN** 系统 SHALL 以基础模式启动 API（embedded Worker 关闭）、独立 Worker 和前端，并分别记录 PID/日志
- **AND** 启动输出 SHALL 说明缺少的模型或依赖，模型相关能力 SHALL 明确不可用

#### Scenario: 自动启用模型
- **WHEN** 未显式设置模型开关，且视觉推理依赖与人物检测权重齐全
- **THEN** 系统 SHALL 启用模型推理
- **AND** API 与 Worker SHALL 接收相同的模型设置

#### Scenario: 显式模型模式
- **WHEN** 开发者显式启用 RTMPose 或其他模型
- **THEN** 系统 SHALL 预检对应运行依赖、配置与可信本地权重，失败时在启动进程前退出并解释原因
- **AND** RTMPose 成功配置 SHALL 保留可信 checkpoint 加载兼容，API 与 Worker SHALL 接收相同设置

#### Scenario: Start command detects occupied ports
- **WHEN** 后端或前端所需端口被其他程序占用
- **THEN** 命令 SHALL 在启动新进程前失败，并用中文报告冲突端口及占用它的进程

#### Scenario: 网站已在运行
- **WHEN** 本项目上次启动的服务仍在运行且健康
- **THEN** 启动命令 SHALL 不再启动第二份进程
- **AND** SHALL 给出访问地址

#### Scenario: 网站只有部分在运行
- **WHEN** 本项目上次启动的 API 与前端仍可访问，但 Worker 已退出或前端代理不通
- **THEN** 启动命令 SHALL 不再启动第二份进程，也 SHALL NOT 报告网站已在运行
- **AND** SHALL 用中文说明异常的服务，并提示在确认没有进行中的录制或上传后先停止再启动

#### Scenario: API reload does not restart Worker
- **WHEN** API 因源码变化 reload
- **THEN** 独立 Worker SHALL 保持运行，PID/日志 SHALL 继续可被停止命令识别

## ADDED Requirements

### Requirement: Mac 一键安装

项目 SHALL 提供可在访达中双击的 Mac 安装入口。安装 SHALL 幂等：逐项检查 Xcode 命令行工具、Homebrew、Python 3.11、Node.js、FFmpeg、后端依赖和前端依赖，只安装缺少或版本不符的部分，并用中文报告每一步结果。本项目服务运行中时，安装 SHALL 不替换依赖。安装 MUST NOT 从网络自动下载模型权重。

#### Scenario: 干净 Mac 安装
- **WHEN** 用户在没有装过依赖的 Mac 上双击安装入口并按提示完成
- **THEN** 安装 SHALL 装好 Python 3.11 后端环境、Node.js、FFmpeg 和前后端依赖
- **AND** 结束时 SHALL 运行自检，并提示双击启动入口启动

#### Scenario: 重复运行安装
- **WHEN** 依赖已齐全时再次运行安装
- **THEN** 已满足的步骤 SHALL 跳过，不重装依赖，不改动数据目录和数据库

#### Scenario: 网站正在运行时安装
- **WHEN** 安装时检测到本项目服务正在运行
- **THEN** 安装 SHALL 跳过替换 Python 与前端依赖的步骤
- **AND** SHALL 提示先停止网站再重新运行安装

#### Scenario: 缺少模型权重
- **WHEN** 本机缺少人物检测、球检测、场地线或比赛状态模型
- **THEN** 安装 SHALL 列出缺少的文件、受影响的功能和获取方式
- **AND** 用户提供模型文件夹时，安装 SHALL 只复制缺少的文件，不覆盖已有文件，并校验 `MODEL_MANIFEST.json` 登记了 SHA-256 的文件，校验不符的文件不采用

#### Scenario: 按文档安装
- **WHEN** 新用户按 README 的 Mac 说明操作
- **THEN** 文档 SHALL 给出安装、启动、停止步骤，以及常见自检提示的含义和处理方法

### Requirement: 启动前自检

项目 SHALL 提供只读的本机自检命令，启动命令 SHALL 在启动进程前执行同一自检。自检 SHALL 检查 Python 与 Node.js 版本和依赖、FFmpeg、端口、数据库完整性、数据目录可写性与磁盘空间、数据库记录引用的外接卷挂载状态、模型权重及其校验和，并对每一项给出中文结论；有问题的项 SHALL 附修复建议。会导致服务无法正确运行或可能损坏数据的问题 SHALL 阻止启动；只影响部分功能的问题 SHALL 作为提醒，启动照常进行并在结束时汇总。自检 MUST NOT 修改数据库、数据目录或媒体文件。

#### Scenario: 缺少 FFmpeg
- **WHEN** 本机找不到 ffmpeg 或 ffprobe
- **THEN** 自检 SHALL 提醒录制与视频合并不可用，并给出安装方式
- **AND** 启动 SHALL 继续

#### Scenario: 外接盘未连接
- **WHEN** 数据库记录引用了某个外接卷，而该卷未挂载
- **THEN** 自检 SHALL 提醒该卷的名称和受影响的记录数量，并说明接上后刷新页面即可
- **AND** 启动 SHALL 继续

#### Scenario: 数据库完整性检查失败
- **WHEN** 数据库文件存在但完整性检查不通过
- **THEN** 自检 SHALL 阻止启动，并提示先备份数据库再处理

#### Scenario: 单独运行自检
- **WHEN** 用户在网站运行时单独运行自检命令
- **THEN** 自检 SHALL 报告运行中服务的健康状态
- **AND** 不得停止、重启或修改任何进程与数据

### Requirement: 启动后健康确认

启动命令 SHALL 在确认 API 健康检查、前端页面、前端到 API 的代理以及 Worker 进程均正常后，才报告就绪。任一项失败时 SHALL 用中文说明失败项和日志位置，并停止本次启动的进程。从访达双击启动时 SHALL 在就绪后打开浏览器。

#### Scenario: 启动成功
- **WHEN** 各服务均在超时前就绪
- **THEN** 命令 SHALL 输出访问地址、自检提醒汇总和停止方法

#### Scenario: 前端代理不通
- **WHEN** API 与前端各自可以访问，但经前端代理访问 API 失败
- **THEN** 命令 SHALL 判定启动失败，提示查看前端日志
- **AND** SHALL 停止本次启动的进程
