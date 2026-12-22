# PB-015 第 1 轮验证记录

干净基线为 1838041，“最终”指第 1 轮交付（提交 2909585）。两次均在 backend 下使用主目录 Python 3.11 环境。

```sh
$P -m pytest -q -rfE -p no:cacheprovider --continue-on-collection-errors --ignore=tests/test_hybrid_ball_regression_fixture.py --ignore=tests/test_sync_recording.py
```

|阶段|通过|失败|收集错误|跳过|警告|
|---|---:|---:|---:|---:|---:|
|基线|2276|41|3|5|22|
|最终|2313|41|3|5|22|
|审查修正后|2327|41|3|5|28|
|叠框修改后（提交 0072004）|2328|41|3|5|28|

按状态及 pytest 节点名排序逐项比较，新增和消失均为 0。环境缺少 jsonschema 和 build，未安装依赖。既有测试只追加用例，未修改原断言。第 1 轮没有改动前端。审查修正改了落点页的球员筛选，前端全部测试 874 项通过，类型检查通过，改动文件的 ESLint 通过。

- 两个 change 的 openspec validate --strict、异常策略检查、git diff --check 通过。
- 全量 ruff 有 3 项原有问题，accept_fast_recovery.py 第 25 行 F401，accept_overlay_stability.py 第 148 行与 migrate_candidate_reviews.py 第 189 行 F841。改动的应用与脚本单独检查通过。
- P3 另做局部候选恢复检查，取已存 trace 第 26 至 29 tick，按第 26 tick 的预测初始化 G3 和 G4，最近观测设为 0.833 秒，第 29 tick（0.967 秒）由 t15 和 t11 接回 G4。这是局部模拟，未改写重放轨迹。完整运行后来已验证：新任务的 P3 从 0.10 秒起没有超过 0.5 秒的缺口。
- P2 在 39.567 至 39.600 秒发生位置跳变，速度峰值 109.37 ft/s，建议与原片对照。击球清单见 [重放报告](replay.md)，归属与统计来自旧产物离线重算，未发布新报告。

## 审查修正

交付后的审查改了分身框取舍、击球人证据、同一次接触的合并、击球计数范围、锚点接力检查、叠加层显示与重建来源、身份充分性统计。同时改了第 1 轮新增测试的预期并补了用例。失败清单与基线仍逐项相同。

对着两个机位的画面核对回合内确认的 15 次击球：

- 13 次是真实击球，人也对。97.90 秒是 P3 发球前拿球，真正的发球约在 98.6 秒，人对。42.13 秒是球从 P1 身边经过，认错。
- 6 次计为发球的击球（38.27、53.07、68.67、81.10、97.90、106.87 秒）都算在实际发球的人身上。
- 漏掉 4 次真实击球：54.20、55.37、112.07 秒判为离人太远，110.13 秒分不清是 P3 还是 P1。
- 计入个人统计的是 14 次。P2 在 83.77 秒的击球在球路里没有自己的一段，上游没有为它生成 Shot，所以少 1 次，与归属无关。

P2 在 39.6 秒前后是同一个人。跳变来自 cam_1 的框在网后切掉了脚，同时 cam_2 缺一帧。报告的“最高速度”取相邻帧速度的最大值，旧产物因此显示 54.8 ft/s，统计起点提前后会显示 109.4 ft/s。双摄改取至少 0.5 秒内的净位移速度后，四人为 7.6–15.7 ft/s。

结果合成试跑：用 job-c8f7d6c2f7 已保存的轨迹、逐帧诊断和球路，在临时目录里走完合成、事件、指标、洞察和报告，写入权限限制在临时目录，未改动原产物。

- 四人门槛由不通过变为通过：覆盖率 99.4%、96.6%、99.4%、99.4%，最长缺口 0.5、1.2、0.5、0.5 秒。起点改到首回合后旧轨迹本身就能通过，所以这不代表开场身份已经修好。
- 叠加层改从核验起点显示：P1 20.6 秒，P2 22.7 秒，P3 3.0 秒，P4 0.1 秒。旧产物从 55.5–62.5 秒才开始。
- 本任务没有可用的回合上下文，队伍指标和厨房线到位率仍不可用，这两项没有在真实数据上验证。

后来的真实录像验收：用提交 `0072004` 重跑 0–120 秒，四人门槛通过，身份核对无误，分身框规则也用这次录像量过，见 [验收记录](../../rerun-0-120-2026-12-22.md)。整场没有跑。

## 两轮共有的失败和收集错误

```text
ERROR tests/test_research_evidence_contract.py
ERROR tests/test_target_subject_contract.py
ERROR tests/test_target_subject_provider.py
FAILED tests/test_research_evidence_cli.py::test_build_creates_the_package
FAILED tests/test_research_evidence_cli.py::test_build_does_not_import_database_models_or_lifespan
FAILED tests/test_research_evidence_cli.py::test_built_manifest_passes_verify
FAILED tests/test_research_evidence_cli.py::test_existing_manifest_is_not_overwritten
FAILED tests/test_research_evidence_cli.py::test_identical_content_at_two_paths_collapses_to_one_asset
FAILED tests/test_research_evidence_cli.py::test_locations_file_holds_the_local_path
FAILED tests/test_research_evidence_cli.py::test_manifest_never_leaks_absolute_paths
FAILED tests/test_research_evidence_cli.py::test_non_media_assets_are_not_held_to_media_admission
FAILED tests/test_research_evidence_cli.py::test_unreadable_asset_with_explicit_id_is_recorded_as_missing
FAILED tests/test_research_evidence_cli.py::test_verify_cli_exit_codes
FAILED tests/test_research_evidence_cli.py::test_verify_fails_when_locations_are_missing
FAILED tests/test_research_evidence_cli_docs.py::test_documented_flow_runs_end_to_end
FAILED tests/test_research_evidence_cli_docs.py::test_retry_into_a_new_directory_succeeds
FAILED tests/test_research_evidence_partial.py::test_historical_failure_is_preserved_as_a_run_ref
FAILED tests/test_research_evidence_partial.py::test_historical_job_without_result_blocks_completeness
FAILED tests/test_research_evidence_partial.py::test_historical_pass_is_recorded_without_a_failure_limitation
FAILED tests/test_research_evidence_partial.py::test_job_without_tracks_gets_no_invented_range
FAILED tests/test_research_evidence_partial.py::test_missing_optional_source_does_not_block
FAILED tests/test_research_evidence_partial.py::test_missing_windows_artifact_blocks_completeness_and_links_the_task
FAILED tests/test_research_evidence_partial.py::test_quality_report_for_another_job_is_not_applied
FAILED tests/test_research_evidence_share.py::test_build_records_tooling_version_and_config_digest
FAILED tests/test_research_evidence_share.py::test_dangling_reference_is_reported
FAILED tests/test_research_evidence_share.py::test_dedup_keeps_each_usage_semantics
FAILED tests/test_research_evidence_share.py::test_deep_verify_covers_every_usage_location
FAILED tests/test_research_evidence_share.py::test_deep_verify_detects_changed_content
FAILED tests/test_research_evidence_share.py::test_deep_verify_passes_on_an_untouched_package
FAILED tests/test_research_evidence_share.py::test_deep_verify_separates_missing_files_from_changed_files
FAILED tests/test_research_evidence_share.py::test_duplicate_locator_across_assets_is_rejected
FAILED tests/test_research_evidence_share.py::test_each_usage_gets_its_own_check_records
FAILED tests/test_research_evidence_share.py::test_fake_video_optional_is_not_marked_verified
FAILED tests/test_research_evidence_share.py::test_local_package_requires_the_local_mapping
FAILED tests/test_research_evidence_share.py::test_missing_ffprobe_is_reported_as_unavailable
FAILED tests/test_research_evidence_share.py::test_missing_optional_asset_keeps_the_package_complete
FAILED tests/test_research_evidence_share.py::test_missing_required_asset_contradicts_a_complete_claim
FAILED tests/test_research_evidence_share.py::test_publish_excludes_the_local_mapping
FAILED tests/test_research_evidence_share.py::test_publish_refuses_to_overwrite
FAILED tests/test_research_evidence_share.py::test_readonly_violation_prevents_verified
FAILED tests/test_research_evidence_share.py::test_shareable_deep_is_not_reported_as_passed
FAILED tests/test_research_evidence_share.py::test_shareable_package_verifies_without_a_local_mapping
FAILED tests/test_research_evidence_share.py::test_verify_requires_a_tooling_record
FAILED tests/test_target_subject_distribution.py::test_sdist_roundtrip_wheel_contains_usable_provider_contracts
```
