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
        progress_by_driver = {number: seconds / lap_seconds for number, _, _, lap_seconds in DRIVERS}
        ranking = sorted(progress_by_driver, key=lambda driver: -progress_by_driver[driver])
        leader = ranking[0]
        leader_duration = next(duration for number, _, _, duration in DRIVERS if number == leader)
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
            if tick % 4 == 0:
                completed = int(progress)
                lap_ms = lap_seconds*1000 if completed else None
                same_lap = int(progress_by_driver[leader]) == completed
                # From the original simulation clock, not estimated from GPS.
                gap = round((seconds-progress*leader_duration)*1000) if seconds and same_lap else None
                records.append(RawEvent("timing", base | {
                    "lap_number": completed+1, "completed_laps": completed,
                    "position": ranking.index(number)+1 if seconds else None,
                    "last_lap_ms": lap_ms, "best_lap_ms": lap_ms,
                    "sector_1_ms": lap_ms//3 if lap_ms else None,
                    "sector_2_ms": lap_ms//3 if lap_ms else None,
                    "sector_3_ms": lap_ms-2*(lap_ms//3) if lap_ms else None,
                    "gap_to_leader_ms": gap,
                }))
    return ReplaySource(manifest, records, mode=SourceMode.FIXTURE, speed=speed)
