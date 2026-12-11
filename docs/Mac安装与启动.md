# Mac 安装与启动

## 首次安装

1. 把完整的项目文件夹放到 Mac 上，在访达中打开。
2. 双击 `install-pickleball.command`。如果弹出 Xcode 命令行工具的安装窗口，装完后再双击一次。
3. 按终端提示安装 Homebrew 和其他依赖。安装 Homebrew 时可能需要输入 Mac 登录密码。
4. 看到「安装完成」后，双击 `start-pickleball.command`。安装日志在项目的 `.runtime/logs/`。

如果访达提示「无法打开，因为它来自身份不明的开发者」，在确认文件来自可信的项目副本后，右键点击该文件，选择「打开」，按系统提示确认。如果系统仍拦截，在「系统设置」→「隐私与安全性」中查看该文件的打开选项。

安装器会检查 Python 3.11、Node.js、FFmpeg 和前后端依赖。Apple 芯片 Mac 会安装视觉推理依赖。Intel Mac 使用基础模式，可以录制、手工标定和查看已有结果。基础模式下，新的人物分析不可用。

## 国内镜像与安装选项

安装器会询问是否使用国内镜像。选择「是」会在本次安装使用中科大 Homebrew 镜像、清华 PyPI 镜像和 npmmirror。已有的下载配置继续生效。

在仓库根目录打开终端，也可以运行：

```bash
./install-pickleball.command --check
./install-pickleball.command --yes --mirror cn
./install-pickleball.command --mirror off
```

`--check` 只显示检查结果和安装计划。`--yes` 用默认选项跳过提问。`--mirror off` 沿用现有下载配置。网站运行时，安装器会跳过前后端依赖更新。需要同步依赖时，先停止网站，再运行安装。

Node.js 已就绪时，也可运行 `npm run app:install`。传入选项时使用 `npm run app:install -- --check` 这样的格式。

## 导入模型

如果有旧电脑或硬盘备份，可以把旧项目根目录或 `models` 文件夹拖进安装器，按回车确认。也可以在命令行指定目录：

```bash
./install-pickleball.command --models-from "/Volumes/Elements/旧项目/models"
```

导入只补齐缺少的文件。清单登记过的文件会校验 SHA-256。请选择可信的本地来源，模型安装器只从指定的本地目录读取权重。

| 模型 | 文件及来源 |
| --- | --- |
| 人物检测 | `models/yolo11n.pt`。也可从旧项目的 `backend/yolo11n.pt` 导入，或手动下载。[YOLO11n 官方权重](https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt) |
| 球检测 | `models/ball/pickleball-ball.pt` 或 `models/ball/tennis-ball.pt`。从可信备份导入。 |
| 场地线 | `models/court-line/best.pt`。从项目模型备份导入，文件须与清单一致。 |
| 比赛状态 | `models/match_state/`。从项目的可信部署备份导入整个模型包。 |
| RTMPose | 可选姿态推理。配置文件和 checkpoint 见 [模型说明](../models/README.md)。 |

## 启动、停止与自检

双击 `start-pickleball.command`。等终端显示「启动完成」，浏览器会打开 `http://localhost:5173`。关掉启动窗口后，网站会继续运行。双击 `stop-pickleball.command` 可停止网站。

在仓库根目录运行 `npm run app:doctor` 查看本机状态。Node.js 尚未装好时，可以用 `./scripts/doctor-local-runtime.sh`。网站运行中也可自检。启动日志在 `.runtime/logs/`。

| 自检提示 | 含义与处理 |
| --- | --- |
| Python、Node.js 或核心依赖缺失（错误） | 双击安装入口。确认后端是 Python 3.11，Node.js 是 20.19+（20.x）或 22.12+。 |
| 依赖版本与锁文件不同（提醒） | 可继续使用。需要同步时先停止网站，再双击安装。 |
| 无法确认前端依赖版本（提醒） | 已找到 Vite，但 npm 的隐藏锁文件缺失或不可读。若前端加载异常，可停止网站后在仓库根目录运行 `npm ci --no-audit --no-fund`。 |
| FFmpeg 或 ffprobe 缺失（提醒） | 录制、合并和部分素材探测不可用。重新运行安装器。 |
| 端口被占用或上次服务未完全运行（错误） | 检查自检显示的进程。确认是本项目残留进程时，用停止入口清理后重启。若端口属于其他程序，请关闭该程序，或给本项目改用空闲端口。 |
| 代理或分析 Worker 不健康（错误） | 查看 `.runtime/logs/` 里的前端或 Worker 日志，停止后再启动。 |
| 数据库完整性检查失败（错误） | 暂停使用，先备份 SQLite 文件及其同名 `-wal`、`-shm` 文件。 |
| 数据库繁忙、无法读取或缺少在线检查所需共享文件（提醒） | 核对路径和权限，停止网站后再自检。 |
| 数据目录不可写或有失效链接 | 修正目录权限和链接目标。不可写会阻止启动。 |
| 磁盘空间不足（提醒） | 录制长视频前清出空间，低于 2 GB 时录制和分析可能失败。 |
| 外接盘未连接或只读（提醒） | 盘没接时接上后刷新页面。只读时可查看已有结果，写入需要可写挂载。 |
| 缺人物权重或视觉依赖（提醒或错误） | 自动模式会以基础模式启动。显式启用推理时要补齐文件和依赖。 |
| 缺球检测、场地线或比赛状态模型（提醒或信息） | 分别影响球路分析、自动标定或自动切分。可导入对应模型；手工标定仍可使用。显式配置了缺失的场地线模型或开启了缺失的比赛状态模型会报错。 |
| 姿态模型、模型校验或设备错误 | 检查模型文件、校验和、依赖及设备设置。按模型说明补齐可信文件，或关闭对应的可选推理。 |

Windows 用户继续使用根目录的 `start-pickleball.cmd` 和 `stop-pickleball.cmd`。见 [本地接手说明](本地接手说明.md)。
