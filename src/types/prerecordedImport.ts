export const prerecordedSlots = ["cam_1", "cam_2"] as const;
export type PrerecordedSlot = (typeof prerecordedSlots)[number];

export interface PrerecordedPrecheckRequest {
  cam_1_path: string;
  cam_2_path: string;
  storage_root: string;
}

export interface PrerecordedImportRequest extends PrerecordedPrecheckRequest {
  title: string;
  venue: string;
  court_name: string;
  match_format: "singles" | "doubles";
  capture_mode: "match" | "practice";
  match_date: string | null;
  camera_labels: Record<PrerecordedSlot, string>;
  confirm_swapped: boolean;
}

export interface PrerecordedImportIssue {
  code: string;
  message: string;
  take_id?: string;
  video_id?: string;
}

export interface PrerecordedImportProbe {
  container: string;
  video_codec: string;
  width: number;
  height: number;
  fps: number;
  avg_frame_rate: string;
  r_frame_rate: string;
  variable_frame_rate: boolean;
  duration_sec: number;
  has_audio: boolean;
  creation_time: string | null;
}

export interface PrerecordedPrecheckSlot {
  path: string;
  file_name?: string | null;
  size_bytes?: number | null;
  mtime?: string | null;
  fingerprint?: string | null;
  probe?: PrerecordedImportProbe | null;
  errors: PrerecordedImportIssue[];
  warnings: PrerecordedImportIssue[];
}

export interface PrerecordedPrecheck {
  ok: boolean;
  import_key: string | null;
  slots: Record<PrerecordedSlot, PrerecordedPrecheckSlot>;
  errors: PrerecordedImportIssue[];
  warnings: PrerecordedImportIssue[];
  existing: { take_id: string } | null;
  active_job: { job_id: string; status: "queued" | "running" } | null;
  swapped_existing_take_id: string | null;
  storage: {
    storage_root: string;
    captures_root: string;
    free_bytes: number | null;
    required_bytes: number | null;
  } | null;
}

export type PrerecordedImportStart =
  | { status: "existing"; take_id: string; job_id: null }
  | { status: "running"; job_id: string; take_id: null };

export type PrerecordedJobPhase =
  | "probing"
  | "copying_cam_1"
  | "copying_cam_2"
  | "extracting_timing"
  | "registering"
  | "completed";

export interface PrerecordedImportJob {
  job_id: string;
  import_key: string;
  status: "queued" | "running" | "completed" | "failed" | "canceled" | "interrupted";
  phase: PrerecordedJobPhase;
  progress: number;
  bytes_copied: number;
  bytes_total: number;
  cancel_requested: boolean;
  take_id: string | null;
  error: PrerecordedImportIssue | null;
  created_at: string;
  updated_at: string;
  request: PrerecordedPrecheckRequest & Partial<PrerecordedImportRequest>;
}

export interface ImportedDualSource {
  take_id: string;
  field_session_id: string;
  import_key: string;
  source_session_type: "prerecorded";
  title: string;
  display_title: string | null;
  display_date: string | null;
  venue: string;
  court_name: string;
  match_format: PrerecordedImportRequest["match_format"];
  capture_mode: PrerecordedImportRequest["capture_mode"];
  started_at: string;
  duration_sec: number;
  fps: number;
  registered_video_ids: Record<PrerecordedSlot, string>;
  camera_slots: Record<PrerecordedSlot, { camera_id: string; label: string; role: "primary" | "secondary" }>;
  media_available: boolean;
  storage_root: string;
  session_dir: string;
  sources: Record<PrerecordedSlot, {
    original_path: string;
    file_name: string;
    size_bytes: number;
    mtime: string;
    sha256: string;
    probe: Partial<PrerecordedImportProbe>;
  }>;
  imported_at: string;
  created_at: string;
}

export interface PrerecordedImportPatch {
  display_title?: string;
  display_date?: string;
}
