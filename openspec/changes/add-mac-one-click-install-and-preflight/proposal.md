# Proposal

## Why

v1.0 可用版以 Mac 为主力机，但一台新 Mac 现在要照 README 手工装 Python 3.11、Node.js、FFmpeg、前后端两套依赖和模型权重。启动脚本的提示是英文，只在某一项出错时退出，看不出依赖、端口、数据库和外接盘的整体状态。双摄结果依赖外接盘 Elements，盘没接时要到页面里才发现。

Notion PB-038 的验收标准是：在一台干净 Mac 上按说明安装成功，双击 `start-pickleball.command` 启动；启动时检查模型权重与 FFmpeg，缺失时有明确提示；Windows 脚本保持可用。

## What Changes

- 新增可双击的 `install-pickleball.command`（同 `npm run app:install`）。安装逐项检查 Xcode 命令行工具、Homebrew、Python 3.11、Node.js、FFmpeg、后端依赖和前端依赖，只装缺少或版本不符的部分。网站运行中时不替换依赖。可选国内镜像。模型权重缺失时列出清单，可从指定文件夹导入并校验 SHA-256，不从网络自动下载模型。
- 新增只读自检 `scripts/pickleball_doctor.py`（同 `npm run app:doctor`）。检查 Python/Node.js 版本与依赖、FFmpeg、端口、数据库完整性、数据目录与磁盘空间、外接盘挂载、模型权重与校验和，每项给出中文结论和修复建议。
- 启动命令在启动进程前运行自检。阻断项在启动前退出；提醒项照常启动，并在结尾汇总。网站已在运行时不重复启动，直接给出地址。
- 启动后确认 API、前端、前端到 API 的代理和 Worker 都正常才报告就绪。双击启动时自动打开浏览器；首次使用尚未安装依赖时，提示并可直接进入安装。
- 未显式设置模型开关时自动判断：视觉推理依赖与人物检测权重齐全则启用模型推理，否则以基础模式启动，并说明缺什么、影响什么。显式启用时仍在启动前严格校验。
- 启动、停止脚本的提示改为中文；README 增加 Mac 安装与启动说明及自检提示对照。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `local-runtime-commands`：增加 Mac 一键安装、启动前自检和启动后健康确认；启动命令的默认模型模式改为自动判断；端口冲突区分「本项目已在运行」和「被其他程序占用」。

## Impact

- 改动 `start-pickleball.command`、`stop-pickleball.command`、`scripts/start-local-runtime.sh`、`scripts/stop-local-runtime.sh`；新增安装脚本、自检脚本、Mac 视觉依赖版本清单、对应测试和文档。不改 API、数据库结构、分析算法和前端页面。
- 自检对数据库只读：以只读方式打开并做 `quick_check`，不迁移、不写入。对外接盘只检查是否挂载、能否读写和剩余空间，不读写素材内容。
- Windows 入口（`start-pickleball.cmd`、`scripts/windows_runtime.py`）行为不变。自检脚本只用 Python 标准库，在 Windows 上也可手动运行。
- Intel Mac 不安装当前的视觉推理依赖（新版 PyTorch 不再提供 Intel Mac 安装包），以基础模式运行。
- 对应 Notion PB-038。回滚方式是恢复旧的启动脚本；新增文件不改动已有数据。
