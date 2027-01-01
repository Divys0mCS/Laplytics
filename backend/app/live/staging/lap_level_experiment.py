"""Single-event retrospective next-timed-non-pit-lap research, separate from Phase 16 telemetry."""
from bisect import bisect_right
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import io
import math
import os
from pathlib import Path
import re

from app.live.staging.research_features import research_authority

REPO = Path(__file__).resolve().parents[4]
PRIVATE = REPO / "backend" / "data" / "private"
SESSIONS = ("Practice 1", "Practice 2", "Practice 3", "Qualifying", "Race")
ROLES = ("train", "train", "development", "exploratory", "exploratory")
COMPOUNDS = ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")
FEATURES = ("previous_lap_seconds", "previous_tyre_life", *("previous_" + x.lower() for x in COMPOUNDS),
            "anchor_minutes", "weather_age_seconds", "air_temp", "track_temp", "humidity",
            "pressure", "wind_speed", "rainfall")
LAP_FIELDS = ("Time", "Driver", "DriverNumber", "LapTime", "LapTimeSeconds", "LapNumber",
              "PitOutTime", "PitInTime", "Compound", "TyreLife", "LapStartTime", "LapStartDate",
              "Deleted", "FastF1Generated", "IsAccurate")
WEATHER_FIELDS = ("Time", "AirTemp", "TrackTemp", "Humidity", "Pressure", "WindSpeed", "Rainfall")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ROWS = 20_000
MAX_WEATHER_AGE_S = 180
# Broad input sanity envelopes, not an assertion of source accuracy.
WEATHER_ENVELOPES = ((-80, 70), (-80, 120), (0, 100), (300, 1200), (0, 100))
MIN_EXAMPLES_PER_SESSION = 10
DURATION = re.compile(r"([0-9]+) days? ([0-9]{2}):([0-9]{2}):([0-9]{2}(?:\.[0-9]{1,9})?)")


def _seconds(value):
    match = DURATION.fullmatch(value)
    if not match:
        raise ValueError("Invalid session-relative time")
    days, hours, minutes, seconds = match.groups()
    if int(hours) >= 24 or int(minutes) >= 60 or float(seconds) >= 60:
        raise ValueError("Invalid session-relative time")
    result = int(days)*86400 + int(hours)*3600 + int(minutes)*60 + float(seconds)
    if not 0 <= result <= 21600:
        raise ValueError("Session time outside six-hour budget")
    return result


def _number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Nonfinite numeric value")
    return result


def _integer(value):
    result = _number(value)
    if not 1 <= result <= 1000 or not result.is_integer():
        raise ValueError("Invalid driver/lap identifier")
    return int(result)


def _boolean(value):
    if value == "True":
        return True
    if value == "False":
        return False
    if value == "":
        return None
    raise ValueError("Invalid Boolean value")


def _read_csv(path, fields):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular local CSV")
    with path.open("rb") as file:
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("CSV byte budget exceeded")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = reader.fieldnames or []
    if len(set(header)) != len(header) or not set(fields) <= set(header):
        raise ValueError("Missing or duplicate CSV columns")
    rows = []
    for row in reader:
        if len(rows) >= MAX_ROWS:
            raise ValueError("CSV row budget exceeded")
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Ragged CSV row")
        rows.append(row)
    if not rows:
        raise ValueError("Empty CSV")
    return rows, sha256(data).hexdigest()


@dataclass(frozen=True)
class Lap:
    driver: int
    number: int
    start: float | None
    end: float
    lap_seconds: float | None
    eligible: bool
    tyre_life: float | None
    compound: str


@dataclass(frozen=True)
class Example:
    # Metadata for diagnostics/isolation, never model inputs.
    driver: int
    target_lap: int
    anchor: float
    target_start: float
    weather_time: float
    vector: tuple[float, ...]
    target: float


def parse_laps(rows, *, season):
    """Retain missing laps in the sequence; do not bridge across them."""
    by_driver = {}
    driver_codes = {}
    code_numbers = {}
    pairs = set()
    origins = []
    for row in rows:
        number = _integer(row["LapNumber"])
        driver = _integer(row["DriverNumber"])
        code = row["Driver"]
        if not re.fullmatch(r"[A-Z0-9]{3}", code):
            raise ValueError("Invalid driver code")
        if (driver_codes.setdefault(driver, code) != code or
                code_numbers.setdefault(code, driver) != driver or
                (driver, number) in pairs):
            raise ValueError("Conflicting or duplicate driver/lap identity")
        pairs.add((driver, number))
        end = _seconds(row["Time"])
        start = _seconds(row["LapStartTime"]) if row["LapStartTime"] else None
        if start is not None and start > end:
            raise ValueError("Lap start follows end")
        if row["LapStartDate"]:
            if start is None:
                raise ValueError("Absolute lap date lacks relative start")
            date = datetime.fromisoformat(row["LapStartDate"])
            # These exports use a timezone-naive source clock. Use it only for
            # within-event ordering; do not claim independent UTC or receipt time.
            if date.tzinfo is not None:
                raise ValueError("Expected documented naive lap date format")
            if date.year != season:
                raise ValueError("Lap date outside declared season")
            origins.append(date - timedelta(seconds=start))
        timing = _number(row["LapTimeSeconds"]) if row["LapTimeSeconds"] else None
        if bool(row["LapTime"]) != (timing is not None):
            raise ValueError("Inconsistent lap timing representations")
        if timing is not None:
            if abs(_seconds(row["LapTime"]) - timing) > .0011:
                raise ValueError("Conflicting lap timing representations")
        deleted, generated, accurate = (_boolean(row[key]) for key in ("Deleted", "FastF1Generated", "IsAccurate"))
        tyre_life = _number(row["TyreLife"]) if row["TyreLife"] else None
        for field in ("PitInTime", "PitOutTime"):
            if row[field]:
                _seconds(row[field])
        # Selection is POST-SESSION and conditional on future label eligibility.
        # It is not a pre-lap classifier or a guarantee the target will be timed.
        eligible = (accurate is True and deleted is False and generated is False
                    and not row["PitInTime"] and not row["PitOutTime"]
                    and start is not None and row["LapStartDate"] != ""
                    and timing is not None and 15 <= timing <= 600)
        by_driver.setdefault(driver, []).append(Lap(driver, number, start, end, timing,
                                                eligible, tyre_life, row["Compound"]))
    if not origins or (max(origins) - min(origins)).total_seconds() > .01:
        raise ValueError("Session origin missing or inconsistent")
    for laps in by_driver.values():
        laps.sort(key=lambda lap: lap.number)
        if any(a.end >= b.end for a,b in zip(laps, laps[1:])):
            raise ValueError("Driver lap times are not chronological")
    return by_driver, min(origins)


def parse_weather(rows):
    times = []
    values = []
    for row in rows:
        time = _seconds(row["Time"])
        if times and time <= times[-1]:
            raise ValueError("Weather timeline is not strictly chronological")
        vector = [_number(row[k]) for k in WEATHER_FIELDS[1:-1]]
        if any(not lo <= value <= hi for value, (lo, hi) in zip(vector, WEATHER_ENVELOPES, strict=True)):
            raise ValueError("Weather value outside diagnostic envelope")
        rainfall = _boolean(row["Rainfall"])
        if rainfall is None:
            raise ValueError("Missing rainfall state")
        times.append(time)
        values.append((*vector, float(rainfall)))
    return times, values


def make_examples(by_driver, weather):
    times, values = weather
    examples = []
    for driver, laps in sorted(by_driver.items()):
        for previous, target in zip(laps, laps[1:]):
            if not (previous.eligible and target.eligible and target.number == previous.number + 1
                    and previous.end <= target.start and previous.tyre_life is not None
                    and 0 <= previous.tyre_life <= 200 and previous.compound in COMPOUNDS):
                continue
            # The following lap's type/tyres, sectors, timing and weather are
            # never read for model inputs. Weather is a strictly backward join.
            index = bisect_right(times, previous.end) - 1
            if index < 0 or previous.end - times[index] > MAX_WEATHER_AGE_S:
                continue
            vector = (previous.lap_seconds, previous.tyre_life,
                      *(float(previous.compound == c) for c in COMPOUNDS),
                      previous.end/60, previous.end-times[index], *values[index])
            examples.append(Example(driver, target.number, previous.end, target.start,
                                    times[index], vector, target.lap_seconds))
    return tuple(examples)


def _directory(path):
    path = Path(path).resolve(strict=True)
    if not path.is_dir() or (path.is_relative_to(REPO) and
            (path == PRIVATE or not path.is_relative_to(PRIVATE))):
        raise ValueError("Use an ignored private or external local directory")
    return path


def prepare_weekend(directory, *, season, event, authority, confirm_private_authorization, env=None):
    """Explicit five-session single-event plan, disjoint by entire session."""
    authority.require()  # models may be fit only after separate ML declaration
    env = os.environ if env is None else env
    if not authority.fictional_self_test and (confirm_private_authorization is not True or
            not env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", "").strip()):
        raise ValueError("Explicit private source authorization required")
    if (type(season) is not int or not 2018 <= season <= 2100 or not isinstance(event, str)
            or not 1 <= len(event) <= 80 or not event.strip() or event != event.strip()
            or any(c in event for c in ("/", "\\", "\0", ":"))):
        raise ValueError("Invalid declared season/event")
    directory = _directory(directory)
    previous_origin = None
    previous_session_end = None
    fingerprints = set()
    digest = sha256(f"lap-level-single-event-v1\0{season}\0{event}\0".encode())
    dataset, summaries = {}, []
    for session, role in zip(SESSIONS, ROLES):
        stem = f"{season}-{event}-{session}"
        laps, lap_hash = _read_csv(directory / f"{stem}.csv", LAP_FIELDS)
        weather, weather_hash = _read_csv(directory / f"{stem}-weather.csv", WEATHER_FIELDS)
        if lap_hash == weather_hash or lap_hash in fingerprints or weather_hash in fingerprints:
            raise ValueError("Reused session export")
        fingerprints.update((lap_hash, weather_hash))
        for h in (lap_hash, weather_hash):
            digest.update(bytes.fromhex(h))
        by_driver, origin = parse_laps(laps, season=season)
        weather_data = parse_weather(weather)
        session_end = origin + timedelta(seconds=max(
            max(lap.end for laps in by_driver.values() for lap in laps), weather_data[0][-1]))
        if previous_origin is not None and (origin <= previous_origin or origin <= previous_session_end):
            raise ValueError("Sessions overlap or are not chronological")
        previous_origin, previous_session_end = origin, session_end
        examples = make_examples(by_driver, weather_data)
        if len(examples) < MIN_EXAMPLES_PER_SESSION:
            raise ValueError("Insufficient eligible examples in a session")
        dataset[session] = examples
        summaries.append({"session": session, "role": role, "lap_rows": len(laps),
                          "weather_rows": len(weather), "drivers": len(by_driver),
                          "eligible_next_lap_examples": len(examples)})
    return dataset, summaries, digest.hexdigest()


def _metrics(examples, predictions):
    targets = [example.target for example in examples]
    baseline = [example.vector[0] for example in examples]
    def error(guess):
        residual = [a-b for a,b in zip(guess, targets, strict=True)]
        return {"mae_s": math.fsum(abs(x) for x in residual)/len(residual),
                "rmse_s": math.sqrt(math.fsum(x*x for x in residual)/len(residual))}
    ridge, persistence = error(predictions), error(baseline)
    return {"examples": len(examples), "ridge": ridge, "persistence": persistence,
            "candidate_improved_mae": ridge["mae_s"] < persistence["mae_s"]}


def evaluate_weekend(dataset, summaries, fingerprint, *, authority):
    """One preregistered fixed candidate; no fitting on development/exploratory sessions."""
    authority.require()
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if set(dataset) != set(SESSIONS):
        raise ValueError("Exact five-session scope required")
    train = (*dataset[SESSIONS[0]], *dataset[SESSIONS[1]])
    model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    model.fit([x.vector for x in train], [x.target for x in train])
    metrics = {}
    for session in SESSIONS[2:]:
        examples = dataset[session]
        metrics[session] = _metrics(examples, model.predict([x.vector for x in examples]))
    return {"classification": "fictional_lap_experiment" if authority.fictional_self_test else "private_single_event_lap_experiment",
            "assessment": "exploratory_only", "fingerprint": fingerprint,
            "sessions": summaries, "train_examples": len(train), "features": FEATURES,
            "candidate": "fixed_ridge_alpha_1", "baseline": "previous_completed_lap_time",
            "metrics": metrics, "candidate_improved_mae_all_assessment_sessions": all(
                m["candidate_improved_mae"] for m in metrics.values()),
            "circuit_count": 1, "cross_circuit_generalization_verified": False,
            "original_observation_receipts_verified": False, "source_identity_independently_verified": False,
            "conditional_completed_timed_nonpit_laps_only": True, "future_outcome_filter_used_for_cohort": True,
            "real_telemetry_experiment_passed": False, "real_ml_enabled": False,
            "production_live_enabled": False, "model_saved": False}


def run_weekend(directory, *, season, event, confirm_private_authorization, confirm_training_authorization, env=None):
    authority = research_authority(confirm_training_authorization=confirm_training_authorization, env=env)
    dataset, summaries, digest = prepare_weekend(directory, season=season, event=event, authority=authority,
            confirm_private_authorization=confirm_private_authorization, env=env)
    return evaluate_weekend(dataset, summaries, digest, authority=authority)
