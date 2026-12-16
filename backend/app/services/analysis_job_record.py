"""Private Job payload. Ordinary model_dump deliberately produces only the DTO."""
from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.analysis_runtime.hashing import digest
from app.schemas.analysis import AnalysisJobSummary


class RecordingSourceSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["recording", "upload"]
    sessionType: Literal["recording", "sync_recording", "prerecorded"] | None = None
    sessionId: str | None = None
    videoId: str | None = None
    captureTakeId: str | None = None
    cameraSlot: Literal["cam_1", "cam_2"] | None = None
    viewBindings: tuple[tuple[str, str, str], ...] = ()
    provenance: Literal["none", "verified_declared", "verified_internal"]
    declaredBy: str
    fingerprint: str

    def identity(self):
        return (self.kind, self.sessionType, self.sessionId, self.videoId, self.captureTakeId,
                self.cameraSlot, self.viewBindings)

    @classmethod
    def build(cls, **values):
        values["viewBindings"] = tuple(sorted(values.get("viewBindings", ())))
        fingerprint = digest(cls.model_construct(**values).identity())
        return cls(**values, fingerprint=fingerprint)

    @model_validator(mode="after")
    def validate_source(self):
        if not self.declaredBy or self.fingerprint != digest(self.identity()):
            raise ValueError("invalid source fingerprint")
        if self.kind == "upload":
            if self.provenance != "none" or any((self.sessionType, self.sessionId, self.captureTakeId,
                                                 self.cameraSlot, self.viewBindings)):
                raise ValueError("invalid upload")
        elif self.provenance == "none" or not (self.sessionId and self.sessionType and self.videoId):
            raise ValueError("incomplete recording")
        if self.viewBindings and (len(self.viewBindings) != 2 or self.cameraSlot is not None
                                  or tuple(sorted(self.viewBindings)) != self.viewBindings
                                  or {b[1] for b in self.viewBindings} != {"cam_1", "cam_2"}
                                  or self.videoId not in {b[0] for b in self.viewBindings}
                                  or not all(all(b) for b in self.viewBindings)):
            raise ValueError("invalid bindings")
        return self


class TrustedArtifactLocation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    storageId: str
    relativeKey: str
    jobId: str
    sourceFingerprint: str
    rootDigest: str
    volumeId: str


class AnalysisJobRecord(AnalysisJobSummary):
    recordingSourceSnapshot: RecordingSourceSnapshot | None = Field(None, exclude=True)
    trustedArtifactLocation: TrustedArtifactLocation | None = Field(None, exclude=True)
    invalidLineage: bool = Field(False, exclude=True)

    @model_validator(mode="after")
    def check_location_binding(self):
        location = self.trustedArtifactLocation
        source = self.recordingSourceSnapshot
        if location and (not source or location.jobId != self.id
                         or location.sourceFingerprint != source.fingerprint
                         or location.relativeKey != (self.id if location.storageId == "outputs" else "analysis/" + self.id)
                         or location.storageId not in ("outputs", f"take:{source.captureTakeId}",
                                                       f"session:{source.sessionType}:{source.sessionId}")):
            raise ValueError("wrong artifact binding")
        return self


def decode_record(payload):
    try:
        return AnalysisJobRecord.model_validate(payload)
    except ValidationError:
        dto = AnalysisJobSummary.model_validate(payload)
        logging.getLogger(__name__).warning("Invalid internal lineage for job %s", dto.id)
        return AnalysisJobRecord(**dto.model_dump(), invalidLineage=True)


def record_payload(job):
    payload = job.model_dump(mode="json")
    if isinstance(job, AnalysisJobRecord):
        for key in ("recordingSourceSnapshot", "trustedArtifactLocation"):
            value = getattr(job, key)
            if value is not None:
                payload[key] = value.model_dump(mode="json")
        if job.invalidLineage:
            payload["invalidLineage"] = True
    return payload
