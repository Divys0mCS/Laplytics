"""Private import contract for processed per-lap JSON, never raw packets."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path

from app.live.staging import tracinginsights_review as source

CLASSIFICATION = "processed_lap_trace"
SOURCE = "TracingInsights JSON (processed lap trace)"
MAX_SELECTED_LAPS = 12
MAX_SELECTED_SAMPLES = 100_000
MAX_PROVIDER_ID = 2**31 - 1
MAX_RELATIVE_SECONDS = 24 * 3600
CHANNELS = {
    "speed": "speed_kph", "throttle": "throttle_pct", "brake": "brake_active",
    "gear": "gear", "rpm": "rpm",
}


class ProcessedLapError(ValueError):
    """Rejected selection, source data or conflicting identity."""


@dataclass(frozen=True)
class ProcessedLap:
    season: int
    event: str
    session: str
    provider_session_key: int
    provider_meeting_key: int
    provider_circuit_key: int
    driver_code: str
    driver_number: int
    lap_number: int
    fingerprint: str
    summary: dict
    samples: dict


def parse_selection(values):
    """Explicitly selected driver/lap pairs, no recursive file discovery."""
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ProcessedLapError("Invalid lap selection")
        code, sep, lap = value.partition(":")
        if not sep or not source.DRIVER.fullmatch(code) or not lap.isascii() or not lap.isdigit():
            raise ProcessedLapError("Use DRIVER:lap_number")
        if len(lap) > 3 or not 1 <= int(lap) <= source.MAX_LAPS or str(int(lap)) != lap:
            raise ProcessedLapError("Unsupported lap number")
        result.append((code, int(lap)))
    if (not 1 <= len(result) <= MAX_SELECTED_LAPS
            or len(set(result)) != len(result)
            or len({code for code, _ in result}) > source.MAX_DRIVERS):
        raise ProcessedLapError("Select up to twelve distinct laps across up to four drivers")
    return tuple(result)


def _fingerprint(reader, code, lap):
    # Per-lap identity is independent of selection ordering. Exact bytes of
    # metadata, timing and telemetry are bound; a changed source is not an
    # automatic overwrite even if the displayable channels happen to match.
    files = ("session_info.json", "drivers.json", f"{code}/laptimes.json",
             f"{code}/{lap}_tel.json")
    values = [(name, reader.file_digests[name]) for name in files]
    return sha256(json.dumps(["processed-lap-v1", values], separators=(",", ":")).encode()).hexdigest()


def read_processed_laps(directory, selected, *, confirm_private_authorization, env=None):
    env = os.environ if env is None else env
    if (confirm_private_authorization is not True or
            not env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", "").strip()):
        raise ProcessedLapError("Explicit authorized private source import required")
    selected = parse_selection(selected)
    reader = source._Reader(source._private_root(Path(directory)))
    prefix, ids, terminal, season, event, session = source._session_metadata(reader)
    if (not terminal or not 1950 <= season <= 2100
            or not 1 <= len(event) <= 100 or not 1 <= len(session) <= 30
            or any(ord(c) < 32 or ord(c) == 127 for c in event + session)
            or any(v > MAX_PROVIDER_ID for v in ids)):
        raise ProcessedLapError("Expected bounded, source-reported finished session metadata")
    entrants = source._drivers(reader)
    timings = {}
    result = []
    total = 0
    for code, lap in selected:
        if code not in entrants or not 1 <= entrants[code] <= 999:
            raise ProcessedLapError("Unknown or invalid selected driver")
        if code not in timings:
            timings[code] = source._timings(reader, code, entrants[code])
        if lap not in timings[code]:
            raise ProcessedLapError("Selected lap is missing from the source timing list")
        tel, report = source._checked_lap(reader, code, lap, prefix)
        if report["samples"] < 2 or any(report["outside"].values()):
            raise ProcessedLapError("Selected trace fails the display channel envelope")
        if any(abs(t) > MAX_RELATIVE_SECONDS for t in tel["time"]):
            raise ProcessedLapError("Relative source time outside import bounds")
        total += report["samples"]
        if total > MAX_SELECTED_SAMPLES:
            raise ProcessedLapError("Selected sample budget exceeded")
        # Preserve the documented relative time axis as supplied: no shift,
        # distance integration, interpolation, synthetic UTC or fake receipts.
        samples = {"time_s": list(tel["time"])}
        for field, name in CHANNELS.items():
            vals = tel[field]
            samples[name] = [
                None if source._missing(value) else
                bool(value) if field == "brake" else
                int(value) if field == "gear" else value
                for value in vals
            ]
        if not any(value is not None for name in CHANNELS.values() for value in samples[name]):
            raise ProcessedLapError("Selected trace has no displayable car channels")
        # Positions are intentionally not persisted: coordinate units/alignment
        # are not certified, and a merged position trace is not a raw GPS stream.
        fingerprint = _fingerprint(reader, code, lap)
        summary = {
            "classification": CLASSIFICATION, "source": SOURCE,
            "season": season, "event": event, "session": session,
            "provider_session_key": ids[0], "provider_meeting_key": ids[1],
            "provider_circuit_key": ids[2], "driver_code": code,
            "driver_number": entrants[code], "lap_number": lap,
            "fingerprint": fingerprint, "sample_count": report["samples"],
            "first_time_s": tel["time"][0], "last_time_s": tel["time"][-1],
            "max_gap_s": report["max_gap_s"],
            "missing": {name: report["missing"][field] for field, name in CHANNELS.items()},
            "source_timing_anchor_available": timings[code][lap],
            "source_reported_finished": True,
            "independent_observation_timestamps_verified": False,
            "raw_telemetry_available": False, "full_session_coverage_verified": False,
        }
        result.append(ProcessedLap(season, event, session, *ids, code, entrants[code],
                                   lap, fingerprint, summary, samples))
    return result
