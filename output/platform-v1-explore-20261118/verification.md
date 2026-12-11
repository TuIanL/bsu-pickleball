# P0-01 核查与验证记录

2026-11-18（北京时间）。测试对象是从 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` 提取到临时目录的副本。

## 基线回归

- 前端使用 Node 20.20.2 和本机依赖的临时副本运行 Vitest 4.1.6，执行 5 文件、53 项，全部通过。第一次启动缺少 Vite 配置导入的代理脚本，从同一 SHA 补入 `scripts/local-api-proxy.ts` 后通过。日志为 `frontend-tests.log`。
- 后端使用本机 Python 3.11.15 及已有 venv，执行 5 文件、93 项，全部通过，另有 2 个依赖弃用警告。Pytest 使用 `backend/tests/conftest.py:24–74,98–127,163–181` 的临时数据目录与 SQLite 隔离。该环境未按锁文件重建，日志为 `backend-tests.log`。

```sh
# 在固定 SHA 的临时源码副本根执行
./node_modules/.bin/vitest run src/pages/AnalysisModeCreation.test.tsx src/pages/AnalysisResultNavigation.test.tsx src/services/libraryAnalysisRouting.test.ts src/services/libraryAdapter.test.ts src/services/analysisClient.test.ts

# 在临时副本 backend 中执行。python 取本机 Python 3.11.15 venv
python -m pytest -q -rs -p no:cacheprovider tests/test_modular_analysis_runtime.py tests/test_analysis_progress_api.py tests/test_analysis_runtime_reliability.py tests/test_analysis_rally_context.py tests/test_recording_lifecycle.py
```

## E2a 定向观察

使用临时 app SQLite、analysis control SQLite、Video JSON、RecordingSession JSON 和产物目录。每个探针在无继承项目配置的进程内先绑定所有数据路径，再导入应用并初始化临时库。FastAPI `TestClient` 在进程内直接调用正式路由。输入媒体是合成占位字节，模型开关关闭，模块输入为合成 SourceSnapshot 与 ModelSnapshot。没有连接真实摄像机或产品服务。

P1 与 P3 共用一个合法的旧式单摄会话夹具。会话有 Video ID，Take 为空。

1. P1 Legacy 初次请求带 `videoId`、基础 metadata 和 `useRallyContext=false`，两层来源均为空。重复请求仅加顶层 `recording_session_id`，观察响应沿用旧 Job。随后加同值 metadata 字段，观察生成新 Job 且两值持久化。按 Session 过滤仅看到新 Job。
2. P3 Modular 登记同一 Video 的合成来源及 `ball.yolo.v1` 模型声明。以同一个来源快照提交 `ball.detect` 和毫秒窗口 [0,1000)。先不带归属，再以 `metadata.recording_session_id` 声明正确 Session，观察响应复用先前无归属 Job。用 `requestNewVersion=true` 再提交，观察同 planHash、新 Job 保存 Session、`previousJobId` 指向无归属 Job。
3. 新建同一临时 SQLite 上的 JobStore，重读 P1/P3 的四个任务，比对 Session、Take、Video。实际 HTTP 状态、ID、签名和关键字段见 `lineage-probe.log`。该探针用 Worker 禁用开关时触发了 Legacy 的同步轻量运行分支，合成夹具任务陆续成为 succeeded。日志里名为 `legacy_canceled` 的观察是已完成任务的取消请求，结果仍为 succeeded。
4. P2 使用新临时数据库、外置模式和未启动的 Worker 复验取消。创建有效来源的 Legacy Job，见 queued；POST cancel 后见 canceled，GET 和独立 JobStore 重读保持两 Session 字段、Video 和空 Take。见 `queued-cancel-probe.log`。

未覆盖带 Take 的真实录制、运行中取消、失败 Job 的浏览器历史、完整后台前端联调、场馆硬件或算法质量。源代码指向的旧文件清理风险未执行真实数据验证。下一阶段按主报告的验收矩阵推进。
