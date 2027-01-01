"""Strict historical-lap exchange format; approval is an operator attestation."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
import json

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_BYTES = 64 * 1024 * 1024
MAX_LAPS = 200_000
Id = Annotated[int, Field(strict=True, ge=1, le=2**53-1)]
Millis = Annotated[int, Field(strict=True, ge=10000, le=600000)]
Label = Annotated[str, Field(strict=True, min_length=1, max_length=160)]
Kind = Literal["practice", "qualifying", "race", "sprint", "sprint_qualifying"]
Quality = Literal["clean", "pit", "neutralized", "invalid", "unknown"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Session(Contract):
    meeting_key: Id
    session_key: Id
    kind: Kind
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    drivers: tuple[Id, ...] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_scope(self):
        if self.ends_at <= self.starts_at or len(set(self.drivers)) != len(self.drivers):
            raise ValueError("Invalid session window or duplicate driver")
        return self


class Lap(Contract):
    session_key: Id
    driver_number: Id
    lap_number: Id
    completed_at: AwareDatetime
    available_at: AwareDatetime
    duration_ms: Millis
    quality: Quality

    @model_validator(mode="after")
    def check_availability(self):
        if self.available_at < self.completed_at:
            raise ValueError("Report cannot precede completion")
        return self


class Dataset(Contract):
    version: Literal["historical-pace-v1"]
    classification: Literal["authorized_historical", "test_fixture"]
    source: Label
    authorization_reference: Label
    sessions: tuple[Session, ...] = Field(min_length=1, max_length=5000)
    laps: tuple[Lap, ...] = Field(min_length=1, max_length=MAX_LAPS)

    @field_validator("source", "authorization_reference")
    @classmethod
    def not_blank(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("Empty or padded provenance value")
        return value

    @model_validator(mode="after")
    def check_identity(self):
        if self.source.startswith("fixture:") != (self.classification == "test_fixture"):
            raise ValueError("Fixture namespace must match classification")
        by_session = {s.session_key: s for s in self.sessions}
        if len(by_session) != len(self.sessions):
            raise ValueError("Duplicate session")
        previous = {}
        for lap in sorted(self.laps, key=lambda r:(r.session_key,r.driver_number,r.lap_number)):
            session = by_session.get(lap.session_key)
            if session is None or lap.driver_number not in session.drivers or not (
                    session.starts_at < lap.completed_at <= session.ends_at):
                raise ValueError("Lap outside declared session scope")
            key = (lap.session_key,lap.driver_number)
            prior = previous.get(key)
            if prior and (lap.lap_number == prior.lap_number or lap.completed_at <= prior.completed_at):
                raise ValueError("Duplicate identity or non-increasing completion")
            previous[key] = lap
        return self


def _unique(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def load_private(path: Path, *, confirm_private_authorization: bool) -> tuple[Dataset,str]:
    """Caller must confirm actual access, model-training and retention permission.

    This checks a declared reference, not the validity of a license. No fetch,
    DB connection, credential read or automatic publication.
    """
    if confirm_private_authorization is not True:
        raise ValueError("Confirm private data and training authorization before opening the file")
    with path.open("rb") as file:
        raw = file.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("Dataset exceeds size limit")
    # Reject ambiguous duplicate fields before validation; strict JSON dates
    # accept ISO timestamps, not untyped numeric epochs.
    json.loads(raw, object_pairs_hook=_unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Non-finite JSON")))
    data = Dataset.model_validate_json(raw, strict=True)
    if data.classification != "authorized_historical":
        raise ValueError("Real research CLI requires declared authorized historical data")
    return data, sha256(raw).hexdigest()
