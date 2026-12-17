// Only replace the transport. Each line goes to FastAPI via pytest's TestClient.
import process from "node:process";
import assert from "node:assert/strict";
import { createInterface } from "node:readline";
import * as api from "../../src/services/analysisClient";
import { createModuleJob, previewModulePlan } from "../../src/services/analysisModuleClient";
import { buildLibraryItems, resolveLibraryItemByRef } from "../../src/services/libraryAdapter";

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
let previousError;
globalThis.fetch = async (url, init) => {
  assert.ok(url.startsWith("/__analysis_api/api/"));
  process.stdout.write(JSON.stringify({ path: url.slice("/__analysis_api".length),
    method: init.method ?? "GET", body: init.body }) + "\n");
  const { status, text } = JSON.parse((await lines.next()).value);
  if (status === 409) previousError = text;
  return new globalThis.Response(text, { status, headers: { "Content-Type": "application/json" } });
};
const metadata = { fileName: "fixture.mp4", sourceFps: 30, matchTitle: "fixture", venue: "court",
  matchDate: "2026-10-17", matchFormat: "doubles", cameraAngle: "baseline", athleteLabel: "A", level: "open" };
const input = { metadata, videoId: "recorded", recordingSessionId: "one", useRallyContext: false };
const first = await api.createAnalysisJob(input);
const ref = { kind: "recording", sourceId: "one" };
assert.deepEqual(first.sourceAssetRef, ref);
assert.equal((await api.getAnalysisJob(first.id)).sourceStatus, "verified_recording");
const next = await api.createAnalysisJob({ ...input, requestNewVersion: true });
assert.equal(next.previousJobId, first.id);
const foreign = await api.createAnalysisJob({ ...input, recordingSessionId: "two" });
const upload = await api.createAnalysisJob({ metadata, videoId: "upload-a" });
const request = { source_ids: ["recorded"], targets: ["ball.detect"], window: { start_ms: 2000, end_ms: 4000 } };
const plan = await previewModulePlan(request);
const mod = await createModuleJob(request, { ...metadata, recording_session_id: "one" }, plan.plan_hash);
assert.equal(mod.planHash, plan.plan_hash);
assert.deepEqual(mod.sourceAssetRef, ref);
const jobs = await api.listAnalysisJobs();
assert.equal(jobs.find(j => j.id === "old").sourceStatus, "unknown");
assert.equal(jobs.find(j => j.id === foreign.id).sourceAssetRef.sourceId, "two");
const cards = await buildLibraryItems({ syncRecordings: [] });
for (const item of [cards.find(c => c.ref.sourceId === "one"), await resolveLibraryItemByRef(ref)]) {
  assert.deepEqual(item.analysisJobs.map(j => j.id).sort(), [first.id, next.id, mod.id].sort());
  assert.ok(item.analysisJobs.some(j => j.id === item.activeAnalysisJobId));
  assert.equal(item.primaryResultAnalysisJobId, first.id);
}
const card = cards.find(c => c.ref.sourceId === "upload-a");
assert.deepEqual(card.analysisJobs.map(j => j.id), [upload.id]);
assert.equal(card.activeAnalysisJobId, upload.id);
assert.equal((await api.getAnalysisResult("old")).job_id, "old");
assert.equal((await api.getAnalysisReport("old")).metadata.recording_session_id, null);
const conflict = { ...input, videoId: "upload-a" };
function ownership(status) {
  return error => error.status === status && error.errorCode === "source_ownership_mismatch" &&
    error.errorDetails !== undefined && api.ownershipErrorMessage(error).includes("录制页");
}
await assert.rejects(api.createAnalysisJob(conflict), ownership(409));
await assert.rejects(api.createAnalysisJob({ ...input, videoId: undefined }),
  e => e.status === 400 && e.errorCode === "recording_source_required" && !api.ownershipErrorMessage(e));
// Replay the exact conflict envelope with the previous server's status.
globalThis.fetch = async () => globalThis.Response.json(JSON.parse(previousError), { status: 400 });
await assert.rejects(api.createAnalysisJob(conflict), ownership(400));
process.stdin.destroy();
