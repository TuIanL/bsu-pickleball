import type { ImportedDualSource } from "../types/prerecordedImport";

export const importedDualSource: ImportedDualSource = {
  take_id: "ct_imported",
  field_session_id: "fs_imported",
  import_key: "ordered-import-key",
  source_session_type: "prerecorded",
  title: "周末双打",
  display_title: null,
  display_date: null,
  venue: "训练馆",
  court_name: "2 号场",
  match_format: "doubles",
  capture_mode: "match",
  started_at: "2026-07-12T04:09:29Z",
  duration_sec: 31.2,
  fps: 59.94,
  registered_video_ids: { cam_1: "imp-a", cam_2: "imp-b" },
  camera_slots: {
    cam_1: { camera_id: "imported-a", label: "底线机位", role: "primary" },
    cam_2: { camera_id: "imported-b", label: "侧边机位", role: "secondary" },
  },
  media_available: true,
  storage_root: "/managed",
  session_dir: "/managed/captures/take-a",
  sources: {
    cam_1: { original_path: "/source/a.mp4", file_name: "a.mp4", size_bytes: 1234, mtime: "2026-07-12T04:09:29Z", sha256: "a", probe: {} },
    cam_2: { original_path: "/source/b.mov", file_name: "b.mov", size_bytes: 5678, mtime: "2026-07-12T04:09:29Z", sha256: "b", probe: {} },
  },
  imported_at: "2026-12-11T10:18:40Z",
  created_at: "2026-12-11T10:18:40Z",
};
