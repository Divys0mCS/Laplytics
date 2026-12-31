"""Original deterministic, synthetic dashboard demonstration (no F1 data).

The path, telemetry and driver identities are generated solely for testing.
Position units are arbitrary. Speed curves are illustrative, not physics.
"""
from datetime import datetime, timedelta, timezone
from math import hypot, pi, sin

from app.live.access import SourceMode
from app.live.discovery import discover_session
from app.live.ingestion import RawEvent
from app.live.replay import ReplaySource

SESSION_KEY = 42
SOURCE = "fixture:dashboard-circuit-v1"
START = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
DURATION = 36
DRIVERS = ((11, "Fixture Alpha", "ALP", 18), (22, "Fixture Beta", "BET", 20),
           (33, "Fixture Gamma", "GAM", 22), (44, "Fixture Delta", "DEL", 24))
POINTS = ((-92, -28), (-50, -28), (-20, -42), (16, -40), (42, -15),
          (75, -15), (88, 8), (70, 32), (31, 35), (12, 15), (-8, 30),
          (-45, 43), (-76, 28), (-96, 5), (-92, -28))
LENGTHS = tuple(hypot(b[0]-a[0], b[1]-a[1]) for a,b in zip(POINTS, POINTS[1:]))


def circuit_geometry():
    return {"session_key": SESSION_KEY, "source": SOURCE, "mode": "fixture",
            "name": "Synthetic test circuit", "frame": SOURCE + "-raw",
            "points": [{"x": x, "y": y} for x,y in POINTS]}


def point_at(progress):
    distance = (progress % 1) * sum(LENGTHS)
    for a, b, length in zip(POINTS, POINTS[1:], LENGTHS):
        if distance <= length:
            fraction = distance / length
            return round(a[0] + fraction * (b[0]-a[0]), 4), round(a[1] + fraction * (b[1]-a[1]), 4)
        distance -= length
    return POINTS[-1]


def dashboard_source(*, speed=1.0):
    manifest = discover_session(SOURCE,
        [{"session_key": SESSION_KEY, "meeting_key": 42, "session_name": "Synthetic circuit practice",
          "date_start": START.isoformat(), "date_end": (START+timedelta(seconds=DURATION)).isoformat()}],
        [{"session_key": SESSION_KEY, "driver_number": number, "full_name": name,
          "name_acronym": code} for number,name,code,_ in DRIVERS], session_key=SESSION_KEY)
    records = []
    for tick in range(DURATION*4+1):
        seconds = tick / 4
        for number, _, _, lap_seconds in DRIVERS:
            progress = seconds / lap_seconds
            x, y = point_at(progress)
            phase = (progress * 5) % 1
            pace = (sin(phase * 2*pi) + 1) / 2
            kmh = round(105 + 165*pace, 1)
            base = {"session_key": SESSION_KEY, "driver_number": number,
                    "date": (START + timedelta(seconds=seconds)).isoformat()}
            records.append(RawEvent("car_data", base | {"speed": kmh,
                "throttle": round(pace*100, 1), "brake": 100 if pace < 0.18 else 0,
                "n_gear": min(8, int(kmh/40)), "rpm": round(5500+pace*7000),
                "drs": 12 if pace > 0.85 else 0}))
            records.append(RawEvent("location", base | {"x": x, "y": y, "z": 0}))
    return ReplaySource(manifest, records, mode=SourceMode.FIXTURE, speed=speed)
