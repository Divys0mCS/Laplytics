"""Versioned telemetry observations shared by future source adapters."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

PositiveId = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
NonNegativeFloat = Annotated[float, Field(ge=0)]
Percentage = Annotated[float, Field(ge=0, le=100)]
Identifier = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Position(ContractModel):
    frame: Identifier
    x_m: float
    y_m: float
    z_m: float | None = None


class TelemetrySample(ContractModel):
    """A source observation with sufficient time or distance to align it."""

    schema_version: Literal[1] = 1
    session_id: PositiveId
    driver_id: PositiveId
    lap_id: PositiveId | None = None

    source: Identifier
    source_record_id: Identifier

    session_time_ms: NonNegativeInt | None = None
    lap_elapsed_ms: NonNegativeInt | None = None
    distance_m: NonNegativeFloat | None = None

    speed_kph: NonNegativeFloat | None = None
    throttle_pct: Percentage | None = None
    brake_pct: Percentage | None = None
    brake_active: bool | None = None
    gear: NonNegativeInt | None = None
    rpm: NonNegativeInt | None = None
    position: Position | None = None

    @model_validator(mode="after")
    def validate_alignment_and_measurement(self):
        if self.lap_elapsed_ms is not None and self.lap_id is None:
            raise ValueError("lap_elapsed_ms requires lap_id")

        if self.session_time_ms is None and (
            self.lap_id is None
            or (self.lap_elapsed_ms is None and self.distance_m is None)
        ):
            raise ValueError("Provide session time or a lap with elapsed time or distance")

        channels = (
            self.speed_kph,
            self.throttle_pct,
            self.brake_pct,
            self.brake_active,
            self.gear,
            self.rpm,
            self.position,
        )
        if all(channel is None for channel in channels):
            raise ValueError("At least one telemetry measurement is required")
        return self
