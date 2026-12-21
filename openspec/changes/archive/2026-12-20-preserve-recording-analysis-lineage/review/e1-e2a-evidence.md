# E1 / E2a 执行记录（任务 7.1）

**结论：E1 与 E2a 全部通过，后端全量没有新增失败。** 矩阵里 56 个带 E2a 级别的验收项都有用真实 FastAPI 路由、临时 SQLite 和临时存储根验证的用例，11 个只要求 E1 的验收项都有单元测试覆盖。

执行时间 2026-12-15（太平洋时间），分支 `claude/project-thread-dwgg8p`，基于 `25b38b9` 加本次提交。

## 命令与结果

后端命令在 worktree 的 `backend/` 下执行，`$P` 为主仓库的 `backend/.venv/bin/python`（3.11）。

| 层级 | 命令 | 结果 |
|---|---|---|
| E1 类型 | `./node_modules/.bin/tsc -b` | 0 错误 |
| E1 静态 | `./node_modules/.bin/eslint .` | 0 错误，44 警告（与基线相同） |
| E1 静态 | `ruff check backend/app`（另查了新增的测试与 E2b 脚本） | 通过 |
| E1 静态 | `$P backend/scripts/check_exception_policy.py --base origin/main` | 19 个改动文件，0 违规 |
| E1 前端 | `./node_modules/.bin/vitest run --pool=threads --maxWorkers=2` | 105 个文件，818 通过，0 失败 |
| E1 前端（来源相关 12 个文件） | 同上，只跑 `analysisLineage`、`analysisClient`、`libraryAdapter`、`LibraryItemWorkspace`、`AnalysisTasksPage`、`AnalysisJobPage`、`AnalysisErrorStates`、`AnalysisModeCreation`、`dualCameraAnalysisGrouping`、`analysisRuntimeStore`、`useModularAnalysisCreation`、`navigationContext` | 141 通过 |
| E1/E2a 后端全量 | `$P -m pytest -q -rfE -p no:cacheprovider --continue-on-collection-errors --ignore=tests/test_hybrid_ball_regression_fixture.py --ignore=tests/test_sync_recording.py` | 2209 通过，41 失败，4 跳过，3 个收集错误，110.9 秒 |
| E2a | `$P -m pytest tests/test_lineage_e2a.py` | 26 通过 |
| E2a | `$P -m pytest tests/test_analysis_projection.py` | 15 通过 |
| E1/E2a | `$P -m pytest tests/test_recording_source_service.py` | 58 通过 |
| E1 | `$P -m pytest tests/test_modular_analysis_runtime.py` | 38 通过 |
| 结构 | `openspec validate preserve-recording-analysis-lineage --strict` | 有效 |
| 结构 | `git diff --check` | 0 问题 |

### 后端失败记录

41 个失败和 3 个收集错误都是既有问题，与第 2b 轮记录的 44 项逐条比对完全一致，没有新增也没有消失：

| 文件 | 失败数 | 原因 |
|---|---:|---|
| `test_research_evidence_cli.py` | 11 | 本机缺 `jsonschema` |
| `test_research_evidence_cli_docs.py` | 2 | 同上 |
| `test_research_evidence_partial.py` | 7 | 同上 |
| `test_research_evidence_share.py` | 20 | 同上 |
| `test_target_subject_distribution.py` | 1 | 同上 |
| 收集错误 3 个（research_evidence 与 target_subject） | — | 同上 |

通过数比第 2c 轮的 2183 多 26，正是新增的 `test_lineage_e2a.py`。

## 新增的 E2a 用例

`backend/tests/test_lineage_e2a.py` 复用 `test_analysis_projection.py` 的 `web` 夹具：真实的分析路由与模块路由、隔离的设置和数据库、临时存储根。需要登记 Take 的用例另用 `take` 夹具写入临时库。

| 用例 | 验证内容 |
|---|---|
| `test_declarations` | 400/404/409/422 各类来源错误都不建任务；唯一 Take 补齐；机位省略、显式匹配与冲突；Take 没有目录时退回 Session 位置；上传视频带默认机位仍按上传处理 |
| `test_explicit_take[legacy/module/bound]` | 显式 Take 不存在返回 404，Modular 带过期计划哈希也先返回来源错误；权威绑定与 metadata 的 Take 冲突返回 409；Take 查询超时返回 503 |
| `test_ambiguous_lookup` | 同一来源有两条 Take 时返回 409，查询只取 2 条 |
| `test_restart_versions[legacy/modular]` | 同源复用、异源新建、同源新版本串前序、异源新版本不串；内部记录经保存、更新和持久化往返不变；模拟重启后经路由重读，归属、版本与可信位置不变 |
| `test_terminal[4 种终态]` | 失败、成功、取消、超时恢复后，内部来源快照与可信位置不变 |
| `test_offline` | 已登记的卷被替换时，结果与报告返回 `location_unavailable`，也不在本地建目录 |
| `test_atomic_requests` | 写入时注入失败不留下任务或计划；并发提交时同源复用、异源分开 |
| `test_history_and_order` | 历史任务的冲突、缺失、坏指纹都判为 unknown 且不遮挡同源候选；六种状态并存时稳定选择；重启后选择不变；登记损坏时旧任务变 unknown、不进列表、载荷不写回 |
| `test_worker_relocation` | worker 重启后按持久化位置找到产物根；位置被改动时返回 `location_unavailable`，不回退 |
| `test_dual_parent` | 双摄 Parent 记录完整三元组绑定；第二路视频变化时不复用 Parent |
| `test_stop_route` | 经真实停录路由自动建任务，来源为 `verified_internal`、`session_stop`（需要 ffmpeg，缺少时跳过） |
| `test_frontend_transport` | 用 esbuild 打包前端真实的 `analysisClient`、`analysisModuleClient`、`libraryAdapter`，经标准输入输出把请求转给 TestClient：Full 请求体、公开投影、素材列表与工作区归属、上传卡、冲突任务的结果与报告、409 与历史 400 的同一错误码 |
| `test_cli_roundtrip` | 既有 CLI 对未登记媒体每次新建独立任务，无素材归属、无版本串联 |
| `test_rollback_reader` | 用固定基线提交里的旧 `StorageService` 读取旧任务的受控产物，新旧任务都能经路由读出报告，旧文件与新记录不变（拿不到该 Git 对象时跳过） |
| `test_plan_boundary` | 不同录制来源的 Modular 任务计划哈希与节点缓存键和改动前算法一致，来源只在内部快照里 |
| `test_bound_submission` | 权威双摄绑定提交成功并记录两路绑定；同步版本过期时返回 `source_binding_stale` |
| `test_reject_bad_location[4 种损坏]` | 可信位置的相对键越界、指纹不符、Job 不符或根未知时拒绝读取 |

## 验收项与用例对照

缩写：`L` = `test_lineage_e2a.py`，`P` = `test_analysis_projection.py`，`R` = `test_recording_source_service.py`，`M` = `test_modular_analysis_runtime.py`，`F` = 前端 Vitest，`E2b` = `review/e2b/evidence.md`。`R` 里用 `api` 夹具的用例同样走真实路由与临时存储。

### 带 E2a 级别的 56 项

| ID | E2a 用例 | 补充（E1 / E2b） |
|---|---|---|
| A-01 | L::`test_frontend_transport`；P::`test_public_roundtrip[legacy]`；L::`test_restart_versions[legacy]` | E2b 10 项 |
| A-02 | L::`test_plan_boundary`；P::`test_public_roundtrip[modular]` | M::`test_recording_plan_isolated_across_sessions` |
| A-03 | L::`test_declarations`；R::`test_upload_unknown_and_signature_change` | — |
| A-04 | L::`test_declarations`；R::`test_error_before_planner` | R::`test_single_declaration_and_missing_take` |
| A-05 | L::`test_declarations`、L::`test_explicit_take`；R::`test_error_before_planner` | — |
| A-06 | L::`test_declarations`；R::`test_error_before_planner` | R::`test_track_and_session_consistency` |
| A-07 | L::`test_declarations`；R::`test_error_before_planner` | R::`test_track_and_session_consistency` |
| A-08 | L::`test_explicit_take`、L::`test_offline`；R::`test_error_before_planner` | R::`test_take_resolution[unavailable]` |
| A-09 | L::`test_history_and_order`、L::`test_declarations` | R::`test_take_resolution[none]` |
| A-10 | L::`test_declarations` | R::`test_take_resolution[unique]`、R::`test_track_and_session_consistency` |
| A-11 | L::`test_history_and_order` | R::`test_stable_selection_and_version`、R::`test_signature_scan_all_states` |
| A-14 | L::`test_ambiguous_lookup` | R::`test_take_resolution[ambiguous]` |
| A-16 | L::`test_declarations`；R::`test_slot_contract` | — |
| A-17 | L::`test_declarations` | — |
| A-18 | L::`test_dual_parent`、L::`test_bound_submission` | R::`test_bound_camera_and_scene` |
| A-19 | L::`test_frontend_transport` | F::`analysisLineage.test.tsx`、`analysisClient.test.ts`、`AnalysisErrorStates.test.tsx`、`AnalysisModeCreation.test.tsx` |
| A-20 | L::`test_stop_route`；R::`test_stop_before_final_snapshot[ok]` | — |
| A-22 | R::`test_no_http_trust`；P::`test_forged_lineage_and_validation_errors` | — |
| A-25 | L::`test_frontend_transport`；P::`test_conflict_direct_result_report` | F::`analysisLineage.test.tsx`、`LibraryItemWorkspace.test.tsx` |
| A-26 | L::`test_restart_versions`、L::`test_declarations` | R::`test_location_priority_and_restart[take]` |
| A-27 | L::`test_restart_versions[modular]` | M::`test_recording_plan_isolated_across_sessions` |
| A-28 | L::`test_restart_versions[modular]`、L::`test_plan_boundary` | M::`test_recording_plan_isolated_across_sessions` |
| A-29 | L::`test_restart_versions[modular]` | — |
| A-30 | L::`test_restart_versions[modular]` | — |
| A-32 | L::`test_history_and_order` | R::`test_historical_identity_and_fingerprint` |
| A-33 | L::`test_history_and_order`；P::`test_conflict_direct_result_report` | R::`test_historical_identity_and_fingerprint`；F::`AnalysisTasksPage.test.tsx` |
| A-35 | L::`test_declarations`、L::`test_explicit_take[bound]` | R::`test_duplicate_declarations` |
| A-36 | L::`test_declarations` | R::`test_single_declaration_and_missing_take` |
| A-37 | L::`test_explicit_take` | R::`test_single_declaration_and_missing_take` |
| A-38 | P::`test_public_roundtrip`；L::`test_history_and_order`、L::`test_declarations` | F::`analysisLineage.test.tsx` |
| A-39 | P::`test_conflict_direct_result_report` | E2b |
| A-40 | L::`test_frontend_transport` | F::`analysisLineage.test.tsx`、`LibraryItemWorkspace.test.tsx`、`libraryAdapter.test.ts`；E2b 12 项 |
| A-41 | P::`test_module_preview_upload_versions`；L::`test_frontend_transport` | F::`analysisLineage.test.tsx` |
| A-42 | L::`test_declarations`、L::`test_history_and_order` | R::`test_location_priority_and_restart[session]` |
| A-43 | L::`test_terminal`、L::`test_restart_versions` | R::`test_location_priority_and_restart[outputs]` |
| A-44 | L::`test_offline` | R::`test_volume_cache` |
| A-46 | R::`test_no_http_trust`；P::`test_forged_lineage_and_validation_errors` | — |
| A-47 | L::`test_worker_relocation`、L::`test_terminal[interrupted]` | R::`test_sqlite_take_restart_and_relocation` |
| A-48 | L::`test_rollback_reader` | R::`test_location_containment_and_legacy_read`、R::`test_legacy_take_read_never_creates_directory` |
| A-49 | L::`test_dual_parent` | R::`test_second_view_identity` |
| A-50 | P::`test_module_preview_upload_versions`；L::`test_atomic_requests` | M::`test_same_bytes_separate_jobs_shared_nodes` |
| A-51 | L::`test_restart_versions` | R::`test_record_lifecycle`、R::`test_legacy_and_corrupt_records` |
| A-52 | L::`test_terminal` | R::`test_record_lifecycle` |
| A-53 | P::`test_public_schema`、P::`test_poll_trace_and_artifacts`、P::`test_result_envelope_redacts_nested_paths`、P::`test_artifact_preflight_never_bypasses_redaction` | E2b（A-01 公开投影检查） |
| A-54 | P::`test_forged_lineage_and_validation_errors`；R::`test_no_http_trust` | — |
| A-55 | P::`test_conflict_direct_result_report`；L::`test_frontend_transport` | F::`AnalysisTasksPage.test.tsx`、`AnalysisJobPage.test.tsx`；E2b 8 项 |
| A-56 | L::`test_history_and_order`、L::`test_declarations` | R::`test_location_priority_and_restart[session_only]` |
| A-57 | L::`test_reject_bad_location`、L::`test_offline` | R::`test_location_containment_and_legacy_read` |
| A-58 | L::`test_rollback_reader` | — |
| A-59 | L::`test_restart_versions[modular]`、L::`test_plan_boundary`、L::`test_bound_submission`、L::`test_stop_route` | R::`test_modular_single_no_sync` |
| A-61 | L::`test_history_and_order` | R::`test_stable_selection_and_version` |
| A-62 | 本文件 | — |
| A-63 | L::`test_cli_roundtrip`；P::`test_cli_without_video_has_no_asset` | M::`test_cli_without_registry_never_reuses` |
| A-64 | L::`test_history_and_order` | R::`test_historical_identity_and_fingerprint` |
| A-67 | L::`test_atomic_requests` | M::`test_module_submit_atomic_by_source` |
| A-68 | L::`test_history_and_order`、L::`test_restart_versions[legacy]` | R::`test_stable_selection_and_version` |

### 只要求 E1 的 11 项

| ID | 用例 |
|---|---|
| A-12 | R::`test_unknown_candidate_creates_independent_job`、R::`test_upload_unknown_and_signature_change` |
| A-13 | R::`test_stable_selection_and_version`、R::`test_signature_scan_all_states` |
| A-15 | R::`test_upload_unknown_and_signature_change` |
| A-21 | R::`test_stop_before_final_snapshot[error]` |
| A-23 | R::`test_stop_before_final_snapshot[gate]` |
| A-31 | M::`test_same_bytes_separate_jobs_shared_nodes`；另有 L::`test_plan_boundary` |
| A-34 | R::`test_historical_identity_and_fingerprint` |
| A-45 | R::`test_location_priority_and_restart`、R::`test_location_containment_and_legacy_read` |
| A-60 | R::`test_historical_identity_and_fingerprint`、R::`test_slot_contract` |
| A-65 | R::`test_signature_scan_all_states`、R::`test_stable_selection_and_version` |
| A-66 | R::`test_upload_unknown_and_signature_change`；M::`test_recording_plan_isolated_across_sessions` |

A-24 是 E2b 的执行要求，见 `e2b/evidence.md`。

## 说明

- 对照表按各用例的断言整理。第 1～2 轮实施报告里的“任务 → 用例 → 验收项”表是起点，本轮新增的 E2a 用例逐条读过断言后补入。
- `test_stop_route` 依赖 ffmpeg，`test_frontend_transport` 依赖前端工具链，`test_rollback_reader` 依赖固定的基线 Git 对象；条件不满足时跳过，不会误报通过。本机三者都实际运行并通过。
- 原有测试没有删除或放宽。
