"""Discover explicit or active sessions using source metadata snapshots."""
from datetime import datetime, timezone
from pydantic import AwareDatetime, Field, model_validator

from app.schemas.canonical_telemetry import ContractModel, Identifier, PositiveId


class SessionIdentity(ContractModel):
    source: Identifier
    session_key: PositiveId
    meeting_key: PositiveId
    name: Identifier
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def ordered(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Session end must follow start")
        return self


class DriverIdentity(ContractModel):
    driver_number: PositiveId
    name: Identifier
    code: Identifier | None = None


class SessionManifest(ContractModel):
    session: SessionIdentity
    drivers: list[DriverIdentity] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_drivers(self):
        if len({d.driver_number for d in self.drivers}) != len(self.drivers):
            raise ValueError("Duplicate driver number in session")
        return self

    @property
    def driver_numbers(self) -> frozenset[int]:
        return frozenset(d.driver_number for d in self.drivers)


def _date(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Expected ISO 8601 timestamp")
    date = datetime.fromisoformat(value)
    if date.tzinfo is None or date.utcoffset() is None:
        raise ValueError("Timestamp must include timezone")
    return date.astimezone(timezone.utc)


def discover_session(source: str, sessions: list[dict], drivers: list[dict], *,
                     session_key: int | None = None, now: datetime | None = None) -> SessionManifest:
    """Adapt OpenF1-shaped metadata without network I/O or local ID assumptions.

    An explicit session can be completed (replay). Automatic selection only
    accepts one active session; overlapping or absent windows require a key.
    """
    if session_key is None and (now is None or now.tzinfo is None or now.utcoffset() is None):
        raise ValueError("Automatic discovery needs an aware clock")
    choices = []
    for row in sessions:
        if session_key is not None and row.get("session_key") != session_key:
            continue
        item = SessionIdentity(source=source, session_key=row["session_key"],
            meeting_key=row["meeting_key"], name=row["session_name"],
            starts_at=_date(row["date_start"]), ends_at=_date(row["date_end"]))
        if session_key is not None or item.starts_at <= now < item.ends_at:
            if item not in choices:
                choices.append(item)
    if len(choices) != 1:
        raise ValueError("Expected exactly one matching session; choose an explicit key")
    session = choices[0]
    identities: dict[int, DriverIdentity] = {}
    for row in drivers:
        if row.get("session_key") != session.session_key:
            continue
        identity = DriverIdentity(driver_number=row["driver_number"],
            name=row["full_name"], code=row.get("name_acronym"))
        previous = identities.get(identity.driver_number)
        if previous is not None and previous != identity:
            raise ValueError("Conflicting session driver metadata")
        identities[identity.driver_number] = identity
    return SessionManifest(session=session, drivers=sorted(identities.values(), key=lambda d:d.driver_number))
