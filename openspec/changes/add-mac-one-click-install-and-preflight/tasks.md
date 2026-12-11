# 实施任务

提案定稿须由负责人批准；PR 合并另行审批。项目状态以 Notion PB-038 为准。

## 1. 自检脚本

- [x] 1.1 新增 `scripts/pickleball_doctor.py`（仅标准库，兼容 Python 3.9+）：环境与依赖、FFmpeg、端口、数据库、数据目录与磁盘、外接盘、模型各项检查，中文分组输出与 `--json`，`report` / `start` 两种模式及退出码
- [x] 1.2 `start` 模式写出决策文件：模型自动判断、人物检测权重路径、比赛状态模型与设备探测；值经 shell 转义，显式设置的环境变量不被覆盖
- [x] 1.3 pytest 覆盖：版本判定、锁文件差异、数据库只读完整性检查、外接盘统计、端口归属、模型自动与显式模式、决策文件可被 Bash 安全读取、report 模式不写任何文件、默认路径与 `backend/app/core/config.py` 一致

## 2. 启动与停止

- [x] 2.1 `scripts/start-local-runtime.sh` 接入共用 PATH 准备、自检与决策文件；移除被自检取代的重复检查；提示改为中文；网站已运行时直接给出地址
- [x] 2.2 启动后确认前端代理与 Worker，输出就绪汇总；由 `start-pickleball.command` 启动时打开浏览器
- [x] 2.3 `start-pickleball.command` 在首次使用缺依赖时提示并可直接进入安装；停止脚本与 `.command` 提示改为中文，停止行为不变
- [x] 2.4 网站只有部分在运行（Worker 已退出或代理不通）时，启动命令报错并提示先停止再启动，不报告“已在运行”

## 3. 一键安装

- [x] 3.1 新增 `scripts/install-mac.sh` 与 `install-pickleball.command`：检查并安装 Xcode 命令行工具（引导）、Homebrew、python@3.11、Node.js、FFmpeg、uv；支持 `--check`、`--yes`、`--mirror`、`--models-from`
- [x] 3.2 Python 依赖按 `backend/requirements-py311.lock` 安装，再装 `backend/requirements-vision-macos.txt`；前端依赖不一致时 `npm ci`；网站运行时跳过这两步
- [x] 3.3 模型清单与从文件夹导入：只补缺少的文件、不覆盖、按清单校验 SHA-256、优先 APFS 克隆复制

## 4. 文档与验收

- [x] 4.1 README 增加 Mac 安装与启动、自检提示对照；`package.json` 增加 `app:install`、`app:doctor`
- [ ] 4.2 在独立的干净副本中从安装走到启动、停止（换端口、独立数据目录，不影响正在运行的网站），记录结果
- [x] 4.3 Windows 回归：`start-pickleball.cmd`、`scripts/windows_runtime.py` 未改动；自检脚本的非 macOS 分支有单测覆盖
