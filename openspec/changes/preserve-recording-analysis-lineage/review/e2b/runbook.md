# E2b 操作手册

按 D-10 在隔离的本地浏览器里验收 A-01、A-40、A-55（A-24 是执行要求本身）。整套流程只用临时目录、临时 SQLite、临时存储根和 ffmpeg 合成的 4 秒视频，不访问 `backend/data`、外接盘或真实摄像机，也不碰正式网站的 8000、5173 端口。

## 准备

| 项 | 本机取值 |
|---|---|
| 后端 Python | 主仓库的 `backend/.venv/bin/python`（3.11）。`start.sh` 先看环境变量 `E2B_PYTHON`，没有就依次找本仓库和上两级主仓库的 venv；`fixtures.py` 也用它运行（下文记作 `$PY`） |
| 取证 Python | 任何装了 Playwright 的 Python，例如 conda 的 `~/miniconda3/bin/python`（Playwright 1.52） |
| 浏览器 | `~/Library/Caches/ms-playwright/chromium_headless_shell-1248/.../chrome-headless-shell`，`run_e2b.py` 默认用它，可用 `--chromium` 换 |
| 其他 | `ffmpeg`、前端依赖（`node_modules`）已就绪 |

## 步骤

在本目录（`review/e2b/`）下执行：

```bash
T=$(mktemp -d /private/tmp/pb031-e2b.XXXXXX)
"$PY" -B fixtures.py "$T"                      # 生成夹具并用 TestClient 自检
bash start.sh "$T"                              # 起隔离实例，打印 BASE=http://127.0.0.1:<随机端口>
python run_e2b.py "$T" "$PWD/evidence"          # 浏览器取证，任一检查失败则退出码为 1
bash stop.sh "$T"                               # 只停 start.sh 记录的两个进程
```

- `start.sh` 在 30000–59999 里随机挑两个空闲端口，排除 8000/5173/8100/5273/8200/5373；后端 API 令牌每次随机生成，只在进程环境里，浏览器经 Vite 代理访问，取证文件里不会出现令牌。
- `stop.sh` 先核对进程身份（启动时间加完整命令行的哈希）再发信号。两边都在 `LC_ALL=C` 下取 `ps` 输出：Python 会把子进程的区域设置强制成 UTF-8，若不固定，中文路径在两边输出不同，停止脚本会误判为“进程已被替换”而拒绝停止。
- 每个临时根只能取证一次：A-01 会新建一条任务，第二次运行时历史条数对不上。`run_e2b.py` 发现根已被用过会直接退出，请重新执行第一步。
- 外部 worker 模式下没有消费者，新任务停在排队，不会跑模型。

## 夹具

| 任务 | 状态 | 内部来源 | 用途 |
|---|---|---|---|
| `job-done-a` | 已完成，有结果和报告 | Session A / Video A / Take A | A 的同源已完成任务 |
| `job-active-a` | 排队中，前序为 `job-done-a` | 同上 | A 的同源活动任务 |
| `job-done-b` | 已完成，有结果和报告 | Session B / Video B / Take B | 对 A 是异源 |
| `job-conflict` | 已完成，有结果和报告 | 无快照、无可信位置；顶层 Session A，metadata 写 Session B | A-39/A-55 的冲突任务 |

两个录制 Session 均已停止，各有一个 Take、一条 Track 和一段合成视频。

## 取证内容

| 验收项 | 浏览器操作与核对 |
|---|---|
| A-40 | 比赛库两张卡的任务数与状态；A、B 工作区的历史条目；B 工作区“查看结果”打开的任务；在 A、B 工作区地址栏伪造 `analysisJob=job-done-b` / `job-conflict`，页面提示“无法确认属于此素材”并去掉参数 |
| A-55 | 一般任务列表里 `job-conflict` 显示“来源未知”且没有“返回录制”；按 ID 打开详情页和报告页，与正常任务表现一致；读取前后其 `payload_json` 哈希不变 |
| A-01 | 从录制工作区点“开始分析”进入创建页，完成四角标定后点“确认并启动分析”；核对创建请求与响应原文、公开投影、库内来源快照与可信位置，以及 A、B 工作区历史的变化 |
| A-24 | 浏览器能解码合成视频；整套在临时根上执行 |

## 输出

| 文件 | 内容 |
|---|---|
| `evidence/summary.json` | 每项检查的结果与细节、截图清单、浏览器控制台错误 |
| `evidence/api/*.json` | 经 Vite 代理取得的接口请求与响应原文（读取前、读取后、A-01 创建） |
| `evidence/db/before.json`、`after.json` | 控制库 `analysis_jobs` 每条任务的状态、`payload_json` 的 SHA-256、来源快照、可信位置与版本前序 |
| `evidence/browser.har` | 浏览器发往 `/__analysis_api/` 的全部请求与响应（视频等二进制正文已去掉） |
| `evidence/screens/*.jpg` | 各步骤截图，文件名以验收编号开头 |

证据里本机路径已替换为 `$T`、`$REPO`、`~`。

## 已知现象

- **四角标定停在“正在读取可标定画面”**：既有问题，与本变更无关。视频在标定组件挂进页面之前就读完了元数据，`onLoadedMetadata` 拿不到元素引用，不会跳到标定帧。取证脚本按页面提示的用户操作点“后一秒”换帧后继续，并在 `summary.json` 里记录；修复另走单独分支。
- **`visualization-data` 返回 404**：合成结果没有可视化产物，正常任务与冲突任务都是如此，属预期。
- **报告标签禁用、报告页显示“暂无有效报告数据”**：合成结果没有球员轨迹和指标，所有任务表现一致。
