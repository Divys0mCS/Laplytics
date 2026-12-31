"""Version 1 downstream protocol. Sequence numbers scope to a stream epoch.

A snapshot replaces the client's state. Observations are complete topic samples,
not provider patches. Missing channels remain unknown, never inferred as zero.
"""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter, model_validator

from app.live.access import SourceMode
from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest
from app.schemas.canonical_telemetry import ContractModel, Identifier, NonNegativeInt, PositiveId

Topic = Literal["car_data", "location", "timing"]
StreamStatus = Literal["idle", "running", "completed", "failed"]
Sequence = Annotated[int, Field(ge=0, le=2**53 - 1)]


class Cursor(ContractModel):
    epoch: UUID
    sequence: Sequence


class Frame(ContractModel):
    version: Literal[1] = 1
    source: Identifier
    session_key: PositiveId
    mode: SourceMode
    cursor: Cursor


class ObservationFrame(Frame):
    type: Literal["observation"] = "observation"
    observation: LiveObservation

    @model_validator(mode="after")
    def scope(self):
        if (self.observation.source, self.observation.session_key) != (self.source, self.session_key):
            raise ValueError("Observation outside stream scope")
        if not self.cursor.sequence:
            raise ValueError("Observation sequence must be positive")
        return self


class SnapshotFrame(Frame):
    type: Literal["snapshot"] = "snapshot"
    manifest: SessionManifest
    status: StreamStatus
    observations: list[ObservationFrame] = Field(max_length=300)

    @model_validator(mode="after")
    def consistent(self):
        if (self.manifest.session.source, self.manifest.session.session_key) != (self.source, self.session_key):
            raise ValueError("Manifest outside stream scope")
        keys = set()
        for item in self.observations:
            identity = (item.observation.driver_number, item.observation.channels.kind)
            if (item.source != self.source or item.session_key != self.session_key
                or item.mode != self.mode or item.cursor.epoch != self.cursor.epoch
                or item.cursor.sequence > self.cursor.sequence
                or identity[0] not in self.manifest.driver_numbers or identity in keys):
                raise ValueError("Invalid snapshot observation")
            keys.add(identity)
        return self


class ResumeFrame(Frame):
    type: Literal["resume"] = "resume"
    # cursor is the high-water mark, not yet acknowledged. The following
    # bootstrap observations and final status frame must be applied in order.
    after: Sequence
    status: StreamStatus

    @model_validator(mode="after")
    def ordered(self):
        if self.after > self.cursor.sequence:
            raise ValueError("Resume cursor ahead of stream")
        return self


class StatusFrame(Frame):
    type: Literal["status"] = "status"
    status: StreamStatus


class HeartbeatFrame(Frame):
    type: Literal["heartbeat"] = "heartbeat"


StreamFrame = Annotated[
    ObservationFrame | SnapshotFrame | ResumeFrame | StatusFrame | HeartbeatFrame,
    Field(discriminator="type"),
]
STREAM_FRAME = TypeAdapter(StreamFrame)
