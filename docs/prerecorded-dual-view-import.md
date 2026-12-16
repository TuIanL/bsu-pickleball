# 预录双机位导入（PB-034）

本文是 OpenSpec change `adapt-prerecorded-dual-view-import` 的接口与文件约定，前后端都以本文为准。行为要求见 `openspec/changes/adapt-prerecorded-dual-view-import/specs/`，设计取舍见同目录 `design.md`。

## 概述

用户在比赛库点「导入双机位视频」，为 A 机位（cam_1，参考机位）和 B 机位（cam_2）各选一个本机视频文件。后端先只读预检，用户确认后在后台把两路文件复制到所选保存位置下的受管 Take 目录，生成 PTS sidecar 和 poster，再在一个数据库事务里创建 FieldSession、CaptureTake（来源类型 `prerecorded`）和两个 CaptureTrack。之后在现有同步锚点工作台人工确认两路同步，就能走现有双摄分析流程。

原始文件只读：导入的任何阶段（预检、复制、失败清理、删除）都不修改、移动、重命名、删除源文件，也不在源文件所在目录写任何文件。

## 标识

| 名称 | 格式 | 说明 |
|------|------|------|
| 内容指纹 `fingerprint` | 64 位小写十六进制 | `fpv1`：SHA-256(`b"fpv1|" + str(size).encode() + b"|" + 前 8 MiB + 后 8 MiB`)；文件不超过 16 MiB 时用全文代替首尾两段 |
| 导入键 `import_key` | 64 位小写十六进制 | SHA-256(`"prerecorded.v1|" + fp(cam_1) + "|" + fp(cam_2)`)；机位顺序进入导入键 |
| CaptureTake id | `ct_<12 hex>` | 沿用现有生成方式，任务开始时预先生成 |
| `source_session_type` / `source_session_id` | `prerecorded` / 导入键 | 由 `uq_take_source` 唯一约束保证幂等 |
| Take 目录名 | `take_import_<UTC YYYYMMDD_HHMMSS>_<6 hex>` | 位于 `<storage_root>/captures/<UTC YYYY-MM-DD>/` 下 |
| 视频 id | `imp-<10 hex>` | VideoMetadata `source = "prerecorded_import"` |
| camera_id | `imported-a` / `imported-b` | 与槽位 cam_1 / cam_2 分开保存；用户填的机位名称存为 `label` |
| 导入任务 id | `pimp_<12 hex>` | |

## 目录与文件

```
<storage_root>/captures/<YYYY-MM-DD>/take_import_<...>/
  .prerecorded-import.json          # 导入标记：job_id、import_key、capture_take_id、status
  manifest.json                     # capture_manifest.v1 + 导入字段（见下）
  metadata/import_source.json       # prerecorded_import_source.v1：原始文件来源
  media/cam_1.<原扩展名小写>          # 副本，复制中为 cam_1.<ext>.part
  media/cam_1.<ext>.pts.jsonl       # 现有 PTS sidecar 约定
  media/cam_1.poster.jpg            # 现有 poster 约定（poster_path_for）
  media/cam_2.<ext>  (+ .pts.jsonl, .poster.jpg)
  timeline/  analysis/  fragments/  # 沿用 create_capture_storage_plan 的目录
```

- 不写 `metadata/recording_session.json`，不写录制分段或时钟数据。
- 任务状态：`<data_dir>/prerecorded-imports/jobs/<job_id>.json`（原子写）。
- 偏好：`<data_dir>/prerecorded-imports/preferences.json`，字段 `last_storage_root`。

### manifest.json

```json
{
  "schema_version": "capture_manifest.v1",
  "capture_take_id": "ct_0123456789ab",
  "source_session_type": "prerecorded",
  "source_session_id": "<import_key>",
  "import_key": "<import_key>",
  "capture_mode": "dual",
  "status": "completed",
  "storage_root": "/Volumes/Elements/...",
  "session_dir": "/Volumes/Elements/.../captures/2026-12-11/take_import_20261211_101500_a1b2c3",
  "associated_video_paths": ["<media/cam_1.mp4 绝对路径>", "<media/cam_2.mp4 绝对路径>"],
  "registered_video_ids": {"cam_1": "imp-0123456789", "cam_2": "imp-abcdef0123"},
  "camera_slots": {
    "cam_1": {"camera_id": "imported-a", "label": "A 机位", "role": "primary"},
    "cam_2": {"camera_id": "imported-b", "label": "B 机位", "role": "secondary"}
  },
  "display_title": null,
  "display_date": null,
  "created_at": "2026-12-11T10:15:00Z"
}
```

`SyncAnchorAssetService` 和 CaptureTrack 修复逻辑在没有 `metadata/recording_session.json` 时会读 `manifest.json` 的 `registered_video_ids` 和 `camera_slots`，不需要改解析代码。

### metadata/import_source.json

```json
{
  "schema_version": "prerecorded_import_source.v1",
  "fingerprint_version": "fpv1",
  "import_key": "<import_key>",
  "job_id": "pimp_0123456789ab",
  "imported_at": "2026-12-11T10:18:40Z",
  "field_session_id": "fs_...",
  "capture_take_id": "ct_...",
  "request": {"title": "", "venue": "", "court_name": "", "match_format": "doubles", "capture_mode": "match", "match_date": null},
  "slots": {
    "cam_1": {
      "original_path": "/Volumes/Elements/.../174_merged.mp4",
      "file_name": "174_merged.mp4",
      "size_bytes": 123456789,
      "mtime": "2026-07-12T04:10:00Z",
      "fingerprint": "<hex>",
      "sha256": "<完整 SHA-256>",
      "probe": {"...": "见预检 probe 字段"},
      "managed_path": "<media/cam_1.mp4 绝对路径>",
      "video_id": "imp-0123456789"
    },
    "cam_2": {"...": "同上"}
  }
}
```

## API

统一前缀 `/api/prerecorded-imports`。错误响应沿用 FastAPI `{"detail": ...}`；需要前端分支处理的错误，`detail` 是 `{"code": "...", "message": "...", ...}` 对象。

### `POST /pick-file`

打开本机原生文件选择框（Mac：`choose file` 限定 `public.movie`；Windows：PowerShell OpenFileDialog；Linux：zenity/kdialog）。

- 请求：`{"slot": "cam_1" | "cam_2"}`（决定提示语「选择 A 机位视频」/「选择 B 机位视频」）
- 200：`{"canceled": false, "path": "/abs/file.mp4"}` 或 `{"canceled": true, "path": ""}`
- 400：没有可用的选择器（`detail` 为说明文字，前端提示改为粘贴路径）
- 503：选择器调用失败

### `GET /defaults`

- 200：`{"storage_root": "<上次导入位置，否则系统默认录制目录>", "source": "last_import" | "default"}`

更换保存位置沿用现有 `POST /api/storage/pick`。

### `POST /precheck`

只读预检，不写数据库、视频登记或目标目录。

请求：

```json
{"cam_1_path": "/abs/a.mp4", "cam_2_path": "/abs/b.mov", "storage_root": "/Volumes/Elements/..."}
```

200：

```json
{
  "ok": true,
  "import_key": "<hex>",
  "slots": {
    "cam_1": {
      "path": "/abs/a.mp4",
      "file_name": "a.mp4",
      "size_bytes": 123,
      "mtime": "2026-07-12T04:10:00Z",
      "fingerprint": "<hex>",
      "probe": {
        "container": "mov,mp4,m4a,3gp,3g2,mj2",
        "video_codec": "h264",
        "width": 1920,
        "height": 1080,
        "fps": 59.94,
        "avg_frame_rate": "60000/1001",
        "r_frame_rate": "60000/1001",
        "variable_frame_rate": false,
        "duration_sec": 31.2,
        "has_audio": true,
        "creation_time": "2026-07-12T04:09:29Z"
      },
      "errors": [],
      "warnings": []
    },
    "cam_2": {"...": "同上"}
  },
  "errors": [],
  "warnings": [{"code": "duration_mismatch", "message": "两路时长相差 42 秒，请确认是同一场比赛"}],
  "existing": null,
  "active_job": null,
  "swapped_existing_take_id": null,
  "storage": {"storage_root": "...", "captures_root": ".../captures", "free_bytes": 800000000000, "required_bytes": 3600000000}
}
```

- `ok`：没有任何阻断错误（两路 `errors` 和顶层 `errors` 都为空）。
- `import_key`：两路指纹都算出来才有，否则为 null。
- `existing`：同一导入键已有素材时为 `{"take_id": "ct_..."}`。导入键即素材身份：受管副本暂时离线也指向这条素材，不会再复制一份；要重新导入需先在比赛库删除它。
- `active_job`：同一导入键有进行中的任务时为 `{"job_id": "...", "status": "queued" | "running"}`。
- `swapped_existing_take_id`：同一对文件已按相反机位导入时为那条素材的 take_id。
- `storage.required_bytes` = 两路大小之和 + `capture_min_free_space_bytes`（1 GiB）。

单路错误码（阻断）：`path_not_found`、`not_a_file`、`not_readable`、`no_video_stream`、`duration_unreadable`、`probe_failed`。

单路提醒码：`non_h264_codec`、`variable_frame_rate`、`already_registered_recording`（附 `video_id`）、`used_in_other_import`（附 `take_id`）。

整体错误码（阻断）：`same_video`（同一路径或指纹相同）、`insufficient_space`、`storage_invalid`。

如果创建受管目录或写入任务、视频登记、数据库会改动源文件所在目录，预检返回 `storage_invalid`，以遵守源目录只读约定。

整体提醒码：`duration_mismatch`（相差超过 10 秒且超过较长一路的 5%）、`resolution_mismatch`、`fps_mismatch`（相差超过 1%）、`swapped_duplicate`（附 `take_id`）。

### `POST ""`（开始导入）

请求：

```json
{
  "cam_1_path": "/abs/a.mp4",
  "cam_2_path": "/abs/b.mov",
  "storage_root": "/Volumes/Elements/...",
  "title": "",
  "venue": "",
  "court_name": "",
  "match_format": "doubles",
  "capture_mode": "match",
  "match_date": null,
  "camera_labels": {"cam_1": "A 机位", "cam_2": "B 机位"},
  "confirm_swapped": false
}
```

- `match_format`：`singles` | `doubles`（必填）；`capture_mode`：`match` | `practice`（默认 `match`）。
- `match_date`：ISO 日期时间；为 null 时取 cam_1 的容器 `creation_time`，没有则取 cam_1 文件修改时间。
- 服务端会重新跑一遍预检，不信任前端结果。

响应：

- 200 `{"status": "existing", "take_id": "ct_...", "job_id": null}`：同一导入键已有素材。
- 202 `{"status": "running", "job_id": "pimp_...", "take_id": null}`：新建任务，或同一导入键已有进行中的任务。
- 409 `detail.code = "swapped_requires_confirmation"`（附 `take_id`）：已按相反机位导入，且 `confirm_swapped` 不是 true。
- 409 `detail.code = "import_in_progress"`（附 `job_id`）：另一对文件正在导入。
- 422 `detail.code = "precheck_failed"`（附 `precheck`）：有阻断错误。

### `GET /jobs/active`

- 200：`{"job": <Job> | null}`，当前 `queued` 或 `running` 的任务。

### `GET /jobs/{job_id}`

- 200：Job；404：不存在。

```json
{
  "job_id": "pimp_0123456789ab",
  "import_key": "<hex>",
  "status": "queued | running | completed | failed | canceled | interrupted",
  "phase": "probing | copying_cam_1 | copying_cam_2 | extracting_timing | registering | completed",
  "progress": 0.42,
  "bytes_copied": 1000000000,
  "bytes_total": 2400000000,
  "cancel_requested": false,
  "take_id": null,
  "error": null,
  "created_at": "2026-12-11T10:15:00Z",
  "updated_at": "2026-12-11T10:16:10Z",
  "request": {"cam_1_path": "...", "cam_2_path": "...", "storage_root": "...", "title": "", "match_format": "doubles"}
}
```

`progress` 是整体进度（0 到 1）：复制按字节占 0 到 0.8，生成帧时间占 0.8 到 0.95，登记占 0.95 到 1。`error` 为 `{"code": "...", "message": "..."}`。

### `POST /jobs/{job_id}/cancel`

- 200：Job（`cancel_requested` 为 true，任务在下一个检查点停止并清理）；已结束的任务原样返回；404：不存在。

### `GET ""`（导入素材列表）

- 200：`{"items": [<ImportedDualSource>, ...]}`，只含已完成、Take 行存在的导入，按 `started_at` 倒序。

### `GET /{take_id}`、`PATCH /{take_id}`

ImportedDualSource：

```json
{
  "take_id": "ct_...",
  "field_session_id": "fs_...",
  "import_key": "<hex>",
  "source_session_type": "prerecorded",
  "title": "<display_title，否则 FieldSession title，否则空串>",
  "display_title": null,
  "display_date": null,
  "venue": "",
  "court_name": "",
  "match_format": "doubles",
  "capture_mode": "match",
  "started_at": "2026-07-12T04:09:29Z",
  "duration_sec": 31.2,
  "fps": 59.94,
  "registered_video_ids": {"cam_1": "imp-...", "cam_2": "imp-..."},
  "camera_slots": {
    "cam_1": {"camera_id": "imported-a", "label": "A 机位", "role": "primary"},
    "cam_2": {"camera_id": "imported-b", "label": "B 机位", "role": "secondary"}
  },
  "media_available": true,
  "storage_root": "...",
  "session_dir": "...",
  "sources": {"cam_1": {"original_path": "...", "file_name": "...", "size_bytes": 0, "mtime": "...", "sha256": "...", "probe": {}}, "cam_2": {}},
  "imported_at": "2026-12-11T10:18:40Z",
  "created_at": "2026-12-11T10:18:40Z"
}
```

- `GET /{take_id}`：404 表示不存在或不是导入素材。
- `PATCH /{take_id}`：请求 `{"display_title"?: string, "display_date"?: "YYYY-MM-DD"}`，空串表示清除；只改该素材 `manifest.json` 的展示字段，返回更新后的 ImportedDualSource。

### `DELETE /{take_id}`

- 200 `{"status": "deleted", "take_id": "ct_..."}`
- 404：不存在或不是导入素材
- 409 `detail.code = "analysis_references"`：仍被分析任务或分析证据引用，需先删除分析结果
- 409 `storage_unavailable` 表示保存磁盘离线、目录越界或归属标记无法验证。系统保留记录和视频登记，请检查磁盘与目录后重试。
- 409 `cleanup_failed` 表示受管目录清理中断。部分副本可能已经删除，系统保留记录和视频登记，恢复连接与写入权限后可重试。

删除范围：Take 受管目录（必须位于 Take 的 `storage_root/captures/` 下，且带导入标记）、两条视频登记、Track 及其子记录、时间线等 Take 子记录、Take 行，以及已经没有 Take 的导入场次。原始文件路径只出现在来源记录里，不会成为删除目标。

## 其它接口的变化

- `GET /api/field-sessions`、`GET /api/field-sessions/{id}`：每个场次新增 `origin`，只含导入素材的场次为 `prerecorded_import`，其它为 `capture`。采集首页隐藏 `prerecorded_import` 场次。
- `DELETE /api/field-sessions/{id}`：场次含导入素材时返回 409，提示到比赛库删除导入素材。
- `GET /api/capture-takes/{id}/sync-anchors/status`：对 `prerecorded` Take，没有有效人工确认时恒为 `required`（有草稿时 `draft`），`analysis_allowed = false`，`reason_codes` 含 `prerecorded_manual_sync_required`，与 `require_manual` 参数无关。
- `GET /api/videos`：导入的视频 `source = "prerecorded_import"`，前端上传列表照旧只显示 `source = "upload"`。

## 前端约定

- 导入页路由 `/library/import`；比赛库页头按钮「导入双机位视频」。
- LibraryItem kind `prerecorded`，sourceId 为 take_id，详情路由 `/library/prerecorded/{takeId}`，卡片显示「导入」标识，来源筛选新增「导入」。
- 双摄分析 CTA：`/capture/takes/{takeId}/analyze`（不带 `session` 参数）。
- 双摄向导和同步工作台按 `take.source_session_type` 分派：`prerecorded` 读 `GET /api/prerecorded-imports/{take_id}`，其它来源照旧读同步录制会话。
- 创建 multiview 任务时 metadata 带 `capture_take_id = take_id`，`recording_session_id = take.source_session_id`（即导入键）。
