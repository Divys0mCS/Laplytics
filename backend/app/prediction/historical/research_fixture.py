"""Original fictional lap sequences for the offline research self-test."""
from datetime import datetime, timedelta, timezone
from random import Random

from app.prediction.historical.dataset import Dataset, Lap, Session


def research_demo() -> Dataset:
    rng = Random(73)
    origin = datetime(2024, 1, 1, tzinfo=timezone.utc)
    sessions, laps = [], []
    for event in range(1, 31):
        start = origin + timedelta(days=event * 7)
        for index, kind in enumerate(("practice", "race")):
            session_start = start + timedelta(days=index)
            key = event * 10 + index
            sessions.append(Session(meeting_key=event, session_key=key, kind=kind, starts_at=session_start,
                                    ends_at=session_start + timedelta(hours=2), drivers=(1, 2, 3, 4)))
            for driver in range(1, 5):
                completed = session_start
                base = 80000 + driver * 1500 + rng.randrange(-1500, 1500)
                for number in range(1, 17):
                    duration = round(base + number * 45 + rng.gauss(0, 400))
                    completed += timedelta(milliseconds=duration)
                    quality = ("pit" if number == 6 and driver == 1 else
                               "unknown" if number == 10 and driver == 2 else
                               "neutralized" if number == 9 and driver == 3 else "clean")
                    delay = 100 if number == 12 and driver == 4 else 1
                    laps.append(Lap(session_key=key, driver_number=driver, lap_number=number,
                                    completed_at=completed, available_at=completed + timedelta(seconds=delay),
                                    duration_ms=duration, quality=quality))
    return Dataset(version="historical-pace-v1", classification="test_fixture", source="fixture:phase10-review",
                   authorization_reference="original synthetic research self-test",
                   sessions=tuple(sessions), laps=tuple(laps))
