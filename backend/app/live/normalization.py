"""Normalize independently timed OpenF1-shaped car/location observations."""
from datetime import datetime, timezone

from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest, _date
from app.live.ingestion import RawEvent


def normalize_record(raw: RawEvent, manifest: SessionManifest, *,
                     received_at: datetime | None = None) -> LiveObservation:
    row = raw.payload
    topic = raw.topic.removeprefix("v1/")
    if topic == "car_data":
        brake = row.get("brake")
        if brake is not None and (type(brake) is not int or brake not in (0, 100)):
            raise ValueError("Expected binary brake state 0 or 100")
        gear = row.get("n_gear")
        if gear is not None and (type(gear) is not int or not 0 <= gear <= 8):
            raise ValueError("Gear outside supported channel range")
        channels = dict(kind=topic, speed_kph=row.get("speed"), throttle_pct=row.get("throttle"),
                        brake_active=None if brake is None else brake == 100,
                        gear=gear, rpm=row.get("rpm"), drs=row.get("drs"))
    elif topic == "location":
        channels = dict(kind=topic, frame=f"{manifest.session.source}-raw", x=row["x"], y=row["y"], z=row.get("z"))
    else:
        raise ValueError("Unsupported telemetry topic")
    if row.get("meeting_key") is not None and row["meeting_key"] != manifest.session.meeting_key:
        raise ValueError("Observation meeting mismatch")
    event = LiveObservation(source=manifest.session.source, session_key=row["session_key"],
        driver_number=row["driver_number"], observed_at=_date(row["date"]),
        received_at=received_at if received_at is not None else datetime.now(timezone.utc), channels=channels)
    if event.session_key != manifest.session.session_key or event.driver_number not in manifest.driver_numbers:
        raise ValueError("Observation outside session manifest")
    return event
