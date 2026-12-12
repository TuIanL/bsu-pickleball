import type { CaptureTakeSummary, SyncRecordingSession } from "../types/report";
import { getPrerecordedImport, getSyncRecording } from "./analysisClient";

export type DualViewTakeSource = Pick<SyncRecordingSession,
  "registered_video_ids" | "duration_sec" | "fps" | "match_format" | "court_name" | "started_at"
> & {
  camera_slots: Record<string, { camera_id: string }>;
  session_id?: string;
  title?: string;
  venue?: string;
};

export function getDualViewTakeSource(
  take: CaptureTakeSummary,
  recordingSessionId = take.source_session_id,
): Promise<DualViewTakeSource> {
  return take.source_session_type === "prerecorded"
    ? getPrerecordedImport(take.id)
    : getSyncRecording(recordingSessionId);
}
