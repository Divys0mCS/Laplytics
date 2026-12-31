"""Provider-scoped, timestamped observations; local DB IDs are never guessed."""
from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.schemas.canonical_telemetry import (
    ContractModel, Identifier, NonNegativeFloat, NonNegativeInt, Percentage, PositiveId,
)


class CarChannels(ContractModel):
    kind: Literal["car_data"] = "car_data"
    speed_kph: NonNegativeFloat | None = None
    throttle_pct: Percentage | None = None
    brake_active: bool | None = None
    gear: NonNegativeInt | None = None
    rpm: NonNegativeInt | None = None
    drs: NonNegativeInt | None = None

    @model_validator(mode="after")
    def must_have_reading(self):
        if all(value is None for name, value in self.model_dump().items() if name != "kind"):
            raise ValueError("Car event requires at least one measured channel")
        return self


class LocationChannels(ContractModel):
    """Raw provider frame: no claim of metres or track-aligned position."""
    kind: Literal["location"] = "location"
    frame: Identifier
    x: float
    y: float
    z: float | None = None


class TimingChannels(ContractModel):
    """Explicit timing report, independent of car speed and position samples.

    Last-lap sectors belong to the completed lap, not the current lap.
    Gap is nullable (e.g. different lap counts or no reliable timing source).
    """
    kind: Literal["timing"] = "timing"
    lap_number: PositiveId
    completed_laps: NonNegativeInt
    position: PositiveId | None = None
    last_lap_ms: PositiveId | None = None
    best_lap_ms: PositiveId | None = None
    sector_1_ms: PositiveId | None = None
    sector_2_ms: PositiveId | None = None
    sector_3_ms: PositiveId | None = None
    gap_to_leader_ms: NonNegativeInt | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.lap_number != self.completed_laps + 1:
            raise ValueError("Inconsistent completed/current lap")
        times = (self.last_lap_ms, self.best_lap_ms, self.sector_1_ms,
                 self.sector_2_ms, self.sector_3_ms)
        if self.completed_laps == 0 and any(v is not None for v in times):
            raise ValueError("No completed lap for lap/sector timings")
        if self.best_lap_ms is not None and self.last_lap_ms is not None and self.best_lap_ms > self.last_lap_ms:
            raise ValueError("Best lap cannot be slower than last lap")
        return self


Channels = Annotated[CarChannels | LocationChannels | TimingChannels, Field(discriminator="kind")]


class LiveObservation(ContractModel):
    schema_version: Literal[1] = 1
    source: Identifier
    session_key: PositiveId
    driver_number: PositiveId
    observed_at: AwareDatetime
    received_at: AwareDatetime
    channels: Channels

    @field_validator("observed_at", "received_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)

    @property
    def record_id(self) -> str:
        # Receipt time is deliberately excluded. Duplicate deliveries are identical
        # source observations even if they were received at different times.
        identity = (self.source, str(self.session_key), str(self.driver_number),
                    self.channels.kind, self.observed_at.isoformat())
        return sha256("\x1f".join(identity).encode()).hexdigest()
