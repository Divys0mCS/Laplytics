"""Bounded, offline parser for processed lap/timing and weather CSV exports.

These are not raw car/location observations. Source timestamps are session
offsets; flag values are source-reported, and missing values stay missing.
"""
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from math import isfinite
from pathlib import Path
import re

SESSION_NAMES = ("Practice 1", "Practice 2", "Practice 3", "Sprint Qualifying",
                 "Sprint", "Qualifying", "Race")
MAX_BYTES = 8 * 1024 * 1024
MAX_LAPS = 5000
MAX_WEATHER = 1000
SOURCE = "TracingInsights CSV (processed lap/weather)"
CLASSIFICATION = "processed_lap_weather"
CODE = re.compile(r"[A-Z0-9]{2,5}")
DURATION = re.compile(r"(?:(\d+) days? )?(\d{1,3}):(\d{2}):(\d{2}(?:\.\d+)?)")
LAP_REQUIRED = {"Driver", "DriverNumber", "Team", "LapNumber", "LapTimeSeconds",
                "Sector1Time", "Sector2Time", "Sector3Time", "Time", "LapStartTime",
                "Deleted", "IsAccurate", "FastF1Generated"}
WEATHER_FIELDS = {"AirTemp": ("air_temp_c", -80, 100), "TrackTemp": ("track_temp_c", -80, 150),
                  "Humidity": ("humidity_pct", 0, 100), "Pressure": ("pressure_hpa", 0, 1600),
                  "WindDirection": ("wind_direction_deg", 0, 360),
                  "WindSpeed": ("wind_speed_mps", 0, 150)}


class WeekendError(ValueError):
    pass


def value(row, key):
    return (row.get(key) or "").strip()


def numeric(raw, name, low=0, high=100000):
    if raw == "":
        return None
    try:
        n = float(raw)
    except ValueError as exc:
        raise WeekendError(f"Invalid numeric field: {name}") from exc
    if not isfinite(n) or not low <= n <= high:
        raise WeekendError(f"Out-of-range field: {name}")
    return n


def integer(raw, name, low=1, high=1000):
    n = numeric(raw, name, low, high)
    if n is None:
        return None
    if not n.is_integer():
        raise WeekendError(f"Non-integral field: {name}")
    return int(n)


def flag(raw, name):
    if raw == "":
        return None
    if raw.lower() not in {"true", "false"}:
        raise WeekendError(f"Invalid boolean field: {name}")
    return raw.lower() == "true"


def seconds(raw, name, *, duration=False):
    if raw == "":
        return None
    match = DURATION.fullmatch(raw)
    if match:
        days, h, m, s = match.groups()
        if int(m) >= 60 or float(s) >= 60:
            raise WeekendError(f"Invalid time field: {name}")
        result = int(days or 0)*86400 + int(h)*3600 + int(m)*60 + float(s)
        result = numeric(str(result), name, 0, 86400)
    else:
        result = numeric(raw, name, 0, 86400)
    if duration and result == 0:
        raise WeekendError(f"Nonpositive duration: {name}")
    return result


def label(raw, name, *, required=False, limit=120):
    if not raw:
        if required:
            raise WeekendError(f"Missing field: {name}")
        return None
    if len(raw) > limit or any(ord(c) < 32 for c in raw):
        raise WeekendError(f"Invalid label: {name}")
    return raw


def records(path, required, maximum):
    with Path(path).open("rb") as f:
        blob = f.read(MAX_BYTES + 1)
    if len(blob) > MAX_BYTES:
        raise WeekendError("CSV size limit exceeded")
    reader = csv.DictReader(StringIO(blob.decode("utf-8-sig"), newline=""))
    columns = reader.fieldnames or []
    if len(columns) != len(set(columns)) or not required.issubset(columns):
        raise WeekendError("CSV missing required or has duplicate columns")
    result = []
    for row in reader:
        if len(result) >= maximum:
            raise WeekendError("CSV row limit exceeded")
        if None in row or any(v is None for v in row.values()):
            raise WeekendError("CSV row width does not match header")
        result.append(row)
    if not result:
        raise WeekendError("CSV contains no records")
    return result, sha256(blob).hexdigest()


def weather_values(row):
    return {target: numeric(value(row, key), key, lo, hi)
            for key, (target, lo, hi) in WEATHER_FIELDS.items()} | {
                "rainfall": flag(value(row, "Rainfall"), "Rainfall")}


def parse_lap(row):
    driver = value(row, "Driver")
    number = integer(value(row, "DriverNumber"), "DriverNumber", 1, 999)
    lap = integer(value(row, "LapNumber"), "LapNumber", 1, 5000)
    if not CODE.fullmatch(driver) or number is None or lap is None:
        raise WeekendError("Missing or invalid driver/lap identity")
    lap_time = seconds(value(row, "LapTimeSeconds"), "LapTimeSeconds", duration=True)
    for alias in ("LapTime", "LapTime_in_seconds"):
        if alias in row:
            other = seconds(value(row, alias), alias, duration=True)
            if (lap_time is None) != (other is None) or (other is not None and abs(other-lap_time) > .00101):
                raise WeekendError("Conflicting lap timing aliases")
    return {
        "driver_code": driver, "driver_number": number, "lap_number": lap,
        "team": label(value(row, "Team"), "Team", required=True),
        "lap_time_seconds": lap_time,
        **{f"sector_{i}_seconds": seconds(value(row, f"Sector{i}Time"), f"Sector{i}Time", duration=True)
           for i in (1, 2, 3)},
        "session_elapsed_seconds": seconds(value(row, "Time"), "Time"),
        "lap_start_elapsed_seconds": seconds(value(row, "LapStartTime"), "LapStartTime"),
        "pit_in_elapsed_seconds": seconds(value(row, "PitInTime"), "PitInTime"),
        "pit_out_elapsed_seconds": seconds(value(row, "PitOutTime"), "PitOutTime"),
        **{target: numeric(value(row, col), col, 0, 600) for col, target in {
            "SpeedI1": "speed_i1_kph", "SpeedI2": "speed_i2_kph",
            "SpeedFL": "speed_finish_kph", "SpeedST": "speed_trap_kph"}.items()},
        "compound": label(value(row, "Compound"), "Compound", limit=30),
        "stint": integer(value(row, "Stint"), "Stint"),
        "tyre_life_laps": numeric(value(row, "TyreLife"), "TyreLife", 0, 1000),
        "fresh_tyre": flag(value(row, "FreshTyre"), "FreshTyre"),
        "position": integer(value(row, "Position"), "Position"),
        "track_status": label(value(row, "TrackStatus"), "TrackStatus", limit=40),
        "qualifying_segment": label(value(row, "QualifyingSession"), "QualifyingSession", limit=20),
        "deleted": flag(value(row, "Deleted"), "Deleted"),
        "accurate": flag(value(row, "IsAccurate"), "IsAccurate"),
        "generated": flag(value(row, "FastF1Generated"), "FastF1Generated"),
        "personal_best": flag(value(row, "IsPersonalBest"), "IsPersonalBest"),
        "weather_elapsed_seconds": seconds(value(row, "WeatherTime"), "WeatherTime"),
        "reported_weather": weather_values(row),
    }


@dataclass(frozen=True)
class WeekendSession:
    season: int
    event: str
    session: str
    laps: list
    weather: list
    lap_sha256: str
    weather_sha256: str

    def summary(self):
        return {"season": self.season, "event": self.event, "session": self.session,
                "source": SOURCE, "classification": CLASSIFICATION, "lap_rows": len(self.laps),
                "timed_laps": sum(r["lap_time_seconds"] is not None for r in self.laps),
                "reported_accurate_laps": sum(r["lap_time_seconds"] is not None and r["accurate"] is True
                                             and r["deleted"] is False and r["generated"] is False for r in self.laps),
                "driver_count": len({r["driver_code"] for r in self.laps}), "weather_rows": len(self.weather),
                "raw_telemetry_available": False}


def parse_session(directory, season, event, session):
    if not (1950 <= season <= 2100 and session in SESSION_NAMES
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .()'-]{0,99}", event)):
        raise WeekendError("Invalid declared session identity")
    prefix = f"{season}-{event}-{session}"
    directory = Path(directory)
    rows, lap_digest = records(directory / (prefix + ".csv"), LAP_REQUIRED, MAX_LAPS)
    weather_rows, weather_digest = records(directory / (prefix + "-weather.csv"),
                                           set(WEATHER_FIELDS) | {"Time", "Rainfall"}, MAX_WEATHER)
    laps = [parse_lap(row) for row in rows]
    identities, numbers, keys = {}, {}, set()
    for row in laps:
        d, n, lap = row["driver_code"], row["driver_number"], row["lap_number"]
        if (d, lap) in keys or identities.setdefault(d, n) != n or numbers.setdefault(n, d) != d:
            raise WeekendError("Duplicate lap or conflicting driver identity")
        keys.add((d, lap))
    weather = [{"session_elapsed_seconds": seconds(value(row, "Time"), "Time"), **weather_values(row)}
               for row in weather_rows]
    if any(r["session_elapsed_seconds"] is None for r in weather):
        raise WeekendError("Weather row missing session time")
    offsets = [r["session_elapsed_seconds"] for r in weather]
    if any(b <= a for a, b in zip(offsets, offsets[1:])):
        raise WeekendError("Weather times must be strictly increasing")
    return WeekendSession(season, event, session, sorted(laps, key=lambda r:(r["driver_code"],r["lap_number"])),
                          weather, lap_digest, weather_digest)
