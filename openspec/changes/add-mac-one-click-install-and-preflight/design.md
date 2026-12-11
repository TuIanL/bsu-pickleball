# Design

## 结构

- `scripts/pickleball_doctor.py`：自检主体，只用 Python 标准库，兼容 Python 3.9+。依赖损坏时也能运行，可单测，Windows 上也能手动跑。
- `scripts/start-local-runtime.sh`：只负责准备 PATH、找到 Python 与 Node.js、调用自检、启动三个进程、等待就绪。原来分散在 Bash 里的模型、依赖、校验和、设备检查移入自检，启动时只 import 一次 torch。
- `scripts/install-mac.sh` 与根目录 `install-pickleball.command`：安装器。安装结束调用自检的 report 模式汇总结果。
- `scripts/local-runtime-env.sh`：三个 Bash 脚本共用的 PATH 准备（Homebrew、`~/.local/bin`、nvm 默认 Node.js）。双击 `.command` 时不一定继承终端里配置好的 PATH。

## 自检模式与退出码

| 模式 | 用途 | 退出码 |
| --- | --- | --- |
| `report`（默认） | 单独排查；网站运行时报告运行状态 | 0 无阻断项，1 有阻断项 |
| `start` | 启动脚本在启动进程前调用，写出决策文件 | 0 可启动，1 有阻断项，3 本项目已在运行且健康 |

`--json` 输出机器可读结果，供安装器与测试使用。

## 决策文件

`start` 模式把自动判断结果写成 Bash 可直接 `source` 的 `KEY='VALUE'` 行（值经 shell 转义），由启动脚本读取。内容包括是否启用模型推理、人物检测权重的绝对路径、比赛状态模型是否启用及设备、场地线和 RTMPose 设备。显式设置过的环境变量原样保留，不被自动判断覆盖。

## 判定等级

- 阻断：后端 Python 环境缺失或不是 3.11；核心后端依赖缺失；Node.js 缺失或低于 Vite 7 要求（20.19 / 22.12）；前端依赖缺失；端口被其他程序占用；数据库 `quick_check` 失败；数据目录不可写；显式启用的模型缺依赖或权重；模型校验和与 `MODEL_MANIFEST.json` 不符；正式比赛状态模型包校验失败。
- 提醒：FFmpeg 缺失；外接盘未连接或只读；磁盘剩余空间低于 10 GB；依赖版本与锁文件不一致；可选模型（球检测、场地线）缺失；自动模式降级为基础模式。

## 外接盘

从数据库只读统计 `capture_takes.storage_root`、`capture_takes.session_dir`、`media_fragments.file_path` 中的 `/Volumes/<卷名>/` 前缀和记录数，再加上数据目录下指向 `/Volumes` 的符号链接、取值在 `/Volumes` 下的 `PICKLEBALL_*_DIR` 环境变量。每个卷只检查是否挂载、能否读写、剩余空间，不遍历素材。

## 端口归属

监听进程是 `.runtime/pids` 记录的进程或其子进程，且后端 `/health` 正常，判为「本项目已在运行」。其他情况判为被其他程序占用，报告进程号和命令。

## 安装器

- 系统组件经 Homebrew 安装（`ffmpeg`、`node`、`uv`、`python@3.11`），缺什么装什么；已有 nvm 管理的合格 Node.js 时不再装。
- Python 依赖用 uv（没有 uv 时用 pip）：先按 `backend/requirements-py311.lock` 装，再装 `backend/requirements-vision-macos.txt`（本机已验证的 ultralytics、torch、torchvision 版本）。Intel Mac 跳过视觉依赖。
- 前端依赖用 `npm ci`；`node_modules` 与 `package-lock.json` 一致时跳过。
- 网站运行中跳过替换依赖的步骤，提示先停止网站。
- 可选国内镜像：Homebrew 用中科大，PyPI 用清华，npm 用 npmmirror。用户已有对应配置时不覆盖。
- 模型导入：只复制缺少的文件，优先 APFS 克隆复制（`cp -c`），不覆盖已有文件；`MODEL_MANIFEST.json` 登记了 SHA-256 的文件校验不符时不采用。
