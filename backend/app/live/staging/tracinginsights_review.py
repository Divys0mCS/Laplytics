"""Read-only qualification of processed TracingInsights season JSON exports.

These are NOT independently observed OpenF1 packets. Never feed them into
the Phase 16 experiment, even when all structural checks pass.
"""
from datetime import datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
from statistics import median

REPO = Path(__file__).resolve().parents[4]
PRIVATE = REPO / "backend" / "data" / "private"
MAX_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_FILES = 512
MAX_DRIVERS = 4
MAX_LAPS = 150
MAX_SAMPLES_PER_LAP = 20_000
MAX_SAMPLES = 500_000
DRIVER = re.compile(r"[A-Z0-9]{3}")
CAR_FIELDS = ("speed", "throttle", "brake", "gear", "rpm")
LOCATION_FIELDS = ("x", "y", "z")
FIELDS = ("time", *CAR_FIELDS, *LOCATION_FIELDS)


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Non-finite JSON literal")


def _positive_integer(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid positive metadata identifier")
    return value


def _numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def _missing(value):
    return value is None or (type(value) is str and value == "None")


def _date(value):
    if not isinstance(value, str):
        raise ValueError("Invalid source time metadata")
    return datetime.fromisoformat(value)


def _columns(obj, fields, *, max_rows):
    if not isinstance(obj, dict) or any(not isinstance(obj.get(k), list) for k in fields):
        raise ValueError("Expected column-array JSON")
    n = len(obj[fields[0]])
    if not 1 <= n <= max_rows or any(len(obj[k]) != n for k in fields):
        raise ValueError("Invalid column-array lengths")
    return n


def _private_root(path):
    path = path.resolve(strict=True)
    if not path.is_dir() or (path.is_relative_to(REPO) and
            (path == PRIVATE or not path.is_relative_to(PRIVATE))):
        raise ValueError("Use an ignored private source directory")
    return path


class _Reader:
    """One file at a time; reject escaping/symlink paths and bound all reads."""
    def __init__(self, root):
        self.root = root
        self.total_bytes = self.files = 0
        self.file_digests = {}
        self.digest = sha256(b"tracinginsights-processed-review-v1\0")

    def path(self, *parts):
        path = self.root.joinpath(*parts)
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("Source path escapes selected directory")
        for component in (path, *path.parents):
            if component == self.root:
                break
            if component.is_symlink():
                raise ValueError("Symlink source paths are not supported")
        return path

    def read(self, *parts):
        path = self.path(*parts)
        if not path.is_file() or self.files >= MAX_FILES:
            raise ValueError("Missing or excessive source files")
        limit = min(MAX_FILE_BYTES, MAX_BYTES - self.total_bytes)
        with path.open("rb") as file:
            raw = file.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Source byte budget exceeded")
        self.files += 1
        self.total_bytes += len(raw)
        # Bind both relative filenames and their exact bytes; no raw output.
        relative = "/".join(parts).encode()
        file_digest = sha256(raw).digest()
        self.file_digests["/".join(parts)] = file_digest.hex()
        self.digest.update(len(relative).to_bytes(8, "big") + relative + file_digest)
        return json.loads(raw, object_pairs_hook=_unique, parse_constant=_reject_constant)


def _session_metadata(reader):
    info = reader.read("session_info.json")
    if not isinstance(info, dict) or not isinstance(info.get("session_info"), dict):
        raise ValueError("Missing session metadata")
    meta = info["session_info"]
    meeting = meta["Meeting"]
    t0 = _date(info["t0_date"])
    year = t0.year  # Documented as session time zero, not an observation timestamp.
    name = meta["Name"]
    event = meeting["Name"]
    if any(not isinstance(x, str) or not x.strip() for x in (name, event)):
        raise ValueError("Invalid event/session names")
    provider_ids = (_positive_integer(meta["Key"]), _positive_integer(meeting["Key"]),
                    _positive_integer(meeting["Circuit"]["Key"]))
    statuses = info["session_status"]
    _columns(statuses, ("Time", "Status"), max_rows=10_000)
    if (any(not _numeric(x) for x in statuses["Time"]) or
            any(a > b for a, b in zip(statuses["Time"], statuses["Time"][1:])) or
            any(not isinstance(x, str) for x in statuses["Status"])):
        raise ValueError("Malformed session status")
    # A final status is supporting evidence only, not full-window proof.
    terminal = statuses["Status"][-1] in {"Finished", "Finalised", "Ends"}
    return f"{year}-{event}-{name}", provider_ids, terminal, year, event, name


def _session(reader):
    return _session_metadata(reader)[:3]


def _drivers(reader):
    obj = reader.read("drivers.json")
    rows = obj.get("drivers")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Invalid driver metadata")
    result = {}
    numbers = set()
    for row in rows:
        code = row["driver"]
        number = row["dn"]
        if not isinstance(code, str) or not DRIVER.fullmatch(code):
            raise ValueError("Invalid driver code")
        if isinstance(number, str) and re.fullmatch(r"[1-9][0-9]{0,2}", number):
            number = int(number)
        _positive_integer(number)
        if code in result or number in numbers:
            raise ValueError("Duplicate driver metadata")
        result[code] = number
        numbers.add(number)
    return result


def _timings(reader, code, number):
    obj = reader.read(code, "laptimes.json")
    fields = ("lap", "drv", "dNum", "lST", "sesT")
    n = _columns(obj, fields, max_rows=MAX_LAPS)
    rows = {}
    for i in range(n):
        lap = _positive_integer(obj["lap"][i])
        if lap > MAX_LAPS or lap in rows or obj["drv"][i] != code:
            raise ValueError("Unexpected lap identity")
        if str(obj["dNum"][i]) != str(number):
            raise ValueError("Driver number mismatch")
        start, end = obj["lST"][i], obj["sesT"][i]
        # Missing timing anchors are retained as missing, never synthesized.
        if (not _missing(start) and not _numeric(start)) or (not _missing(end) and not _numeric(end)):
            raise ValueError("Malformed lap times")
        valid = _numeric(start) and _numeric(end) and end > start
        rows[lap] = valid
    return rows


def _checked_lap(reader, code, lap, prefix):
    obj = reader.read(code, f"{lap}_tel.json")
    if not isinstance(obj, dict) or not isinstance(obj.get("tel"), dict):
        raise ValueError("Missing telemetry")
    tel = obj["tel"]
    if tel.get("dataKey") != f"{prefix}-{code}-{lap}":
        raise ValueError("Telemetry identity mismatch")
    n = _columns(tel, FIELDS, max_rows=MAX_SAMPLES_PER_LAP)
    times = tel["time"]
    if any(not _numeric(t) for t in times):
        raise ValueError("Invalid relative sample time")
    gaps = [b - a for a, b in zip(times, times[1:])]
    if any(not math.isfinite(gap) or gap <= 0 for gap in gaps):
        raise ValueError("Non-increasing relative sample times")
    missing = {k: 0 for k in FIELDS[1:]}
    outside = {k: 0 for k in CAR_FIELDS}
    complete = 0
    for i in range(n):
        complete += all(not _missing(tel[k][i]) for k in CAR_FIELDS)
        for k in FIELDS[1:]:
            value = tel[k][i]
            if _missing(value):
                missing[k] += 1
                continue
            if k == "brake":
                if (type(value) not in (int, bool)) or value not in (0, 1):
                    raise ValueError("Invalid binary brake field")
                continue
            if not _numeric(value):
                raise ValueError("Malformed numeric telemetry")
            if k == "speed" and not 0 <= value <= 400:
                outside[k] += 1
            elif k == "throttle" and not 0 <= value <= 100:
                outside[k] += 1
            elif k == "gear" and (not 0 <= value <= 8 or not float(value).is_integer()):
                outside[k] += 1
            elif k == "rpm" and not 0 <= value <= 20_000:
                outside[k] += 1
    span = times[-1] - times[0]
    if not math.isfinite(span):
        raise ValueError("Invalid relative time span")
    return tel, {"samples": n, "complete_car_samples": complete, "missing": missing,
            "outside": outside, "median_interval_s": median(gaps) if gaps else None,
            "max_gap_s": max(gaps, default=None), "elapsed_span_s": span,
            "source_column_present": "Source" in tel,
            "absolute_timestamp_column_present": "Date" in tel}


def _lap(reader, code, lap, prefix):
    return _checked_lap(reader, code, lap, prefix)[1]


def review_tracinginsights(directory, drivers, *, confirm_private_authorization, env=None):
    """Aggregate structure/quality only; no raw rows or synthesized observations."""
    env = os.environ if env is None else env
    if (confirm_private_authorization is not True or
            not env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", "").strip()):
        raise ValueError("Explicit authorized private source review required")
    drivers = tuple(drivers)
    if (not 1 <= len(drivers) <= MAX_DRIVERS or len(set(drivers)) != len(drivers) or
            any(not isinstance(code, str) or not DRIVER.fullmatch(code) for code in drivers)):
        raise ValueError("Choose one to four distinct driver codes")
    reader = _Reader(_private_root(Path(directory)))
    prefix, ids, terminal = _session(reader)
    entrants = _drivers(reader)
    if not set(drivers) <= set(entrants):
        raise ValueError("Unknown selected driver")
    result = []
    total = 0
    for code in sorted(drivers):
        timings = _timings(reader, code, entrants[code])
        row = {"timed_laps_listed": len(timings), "timing_anchors_valid": sum(timings.values()),
               "telemetry_laps_present": 0, "telemetry_laps_missing": 0, "samples": 0,
               "complete_car_samples": 0, "missing_fields": dict.fromkeys(FIELDS[1:], 0),
               "outside_diagnostic_envelope": dict.fromkeys(CAR_FIELDS, 0),
               "max_within_lap_gap_s": None, "median_of_lap_median_intervals_s": None,
               "source_column_present_in_all_laps": True, "absolute_timestamp_column_present_in_all_laps": True}
        medians = []
        for lap in sorted(timings):
            path = reader.path(code, f"{lap}_tel.json")
            if not path.exists():
                row["telemetry_laps_missing"] += 1
                continue
            info = _lap(reader, code, lap, prefix)
            total += info["samples"]
            if total > MAX_SAMPLES:
                raise ValueError("Source sample budget exceeded")
            row["telemetry_laps_present"] += 1
            row["samples"] += info["samples"]
            row["complete_car_samples"] += info["complete_car_samples"]
            for field in row["missing_fields"]:
                row["missing_fields"][field] += info["missing"][field]
            for field in row["outside_diagnostic_envelope"]:
                row["outside_diagnostic_envelope"][field] += info["outside"][field]
            if info["max_gap_s"] is not None:
                row["max_within_lap_gap_s"] = max(row["max_within_lap_gap_s"] or 0, info["max_gap_s"])
                medians.append(info["median_interval_s"])
            row["source_column_present_in_all_laps"] &= info["source_column_present"]
            row["absolute_timestamp_column_present_in_all_laps"] &= info["absolute_timestamp_column_present"]
        if not row["telemetry_laps_present"]:
            row["source_column_present_in_all_laps"] = row["absolute_timestamp_column_present_in_all_laps"] = False
        if medians:
            row["median_of_lap_median_intervals_s"] = median(medians)
        result.append(row)
    return {
        "classification": "private_processed_tracinginsights_review",
        "assessment": "processed_archive_not_eligible_for_raw_session_replay",
        "source_session_key": ids[0], "source_meeting_key": ids[1], "source_circuit_key": ids[2],
        "openf1_identity_crosswalk_verified": False, "terminal_status_reported": terminal,
        "declared_entrants": len(entrants), "selected_drivers": len(drivers), "drivers": result,
        "processed_samples": total, "files_read": reader.files, "bytes_read": reader.total_bytes,
        "fingerprint": reader.digest.hexdigest(),
        "independent_observation_timestamps_verified": False,
        "causal_observed_channels_verified": False, "full_session_coverage_verified": False,
        "real_ml_enabled": False, "production_live_enabled": False,
        "rejection_reasons": ["lap-relative processed telemetry", "independent observation provenance not preserved",
                              "processed channels may include interpolated or derived values", "no continuous raw session proof"],
    }
