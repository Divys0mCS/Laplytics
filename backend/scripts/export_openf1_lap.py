"""Export a historical OpenF1 lap to canonical telemetry JSON."""

import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.schemas.canonical_telemetry import TelemetrySample

BASE_URL = "https://api.openf1.org/v1"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("OpenF1 timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def lap_window(lap):
    if lap.get("is_pit_out_lap"):
        raise ValueError("Cannot export a pit-out lap")
    duration = lap.get("lap_duration")
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("A positive lap duration is required")
    start = timestamp(lap["date_start"])
    return start, start + timedelta(seconds=duration)


def normalize_lap(lap, rows, session_key, driver_number, session_id, driver_id, lap_id):
    start, end = lap_window(lap)
    observations = {}
    for row in rows:
        observed = timestamp(row["date"])
        if not start <= observed < end:
            continue
        brake = row.get("brake")
        if brake is not None and brake not in (0, 100):
            raise ValueError("Unsupported OpenF1 brake state")
        sample = TelemetrySample(
            session_id=session_id,
            driver_id=driver_id,
            lap_id=lap_id,
            source="openf1/car_data",
            source_record_id=f"{session_key}:{driver_number}:{observed.isoformat()}",
            lap_elapsed_ms=round((observed - start).total_seconds() * 1000),
            speed_kph=row.get("speed"),
            throttle_pct=row.get("throttle"),
            brake_active=None if brake is None else brake == 100,
            gear=row.get("n_gear"),
            rpm=row.get("rpm"),
        )
        if observed in observations and observations[observed] != sample:
            raise ValueError("Conflicting OpenF1 observations at the same timestamp")
        observations[observed] = sample
    samples = [observations[time] for time in sorted(observations)]
    if not samples:
        raise ValueError("No car telemetry found inside the lap window")
    elapsed = [sample.lap_elapsed_ms for sample in samples]
    metadata = {
        "source_session_key": session_key,
        "source_driver_number": driver_number,
        "source_lap_number": lap["lap_number"],
        "approximate_lap_start_utc": start.isoformat(),
        "lap_duration_seconds": lap["lap_duration"],
        "sample_count": len(samples),
        "leading_gap_ms": elapsed[0],
        "trailing_gap_ms": round((end - start).total_seconds() * 1000) - elapsed[-1],
        "max_internal_gap_ms": max((b - a for a, b in zip(elapsed, elapsed[1:])), default=None),
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "normalization_version": 1,
    }
    return metadata, samples


def fetch_rows(client, endpoint, params):
    body = bytearray()
    with client.stream("GET", f"{BASE_URL}/{endpoint}", params=params) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("OpenF1 response exceeded the export size limit")
    rows = json.loads(body)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Unexpected OpenF1 response format")
    return rows


def export_lap(client, args):
    identity = {"session_key": args.session_key, "driver_number": args.driver_number}
    laps = fetch_rows(client, "laps", identity | {"lap_number": args.lap_number})
    if len(laps) != 1:
        raise ValueError(f"Expected one lap from OpenF1, received {len(laps)}")
    lap = laps[0]
    start, end = lap_window(lap)
    rows = fetch_rows(client, "car_data", identity | {
        "date>": (start - timedelta(milliseconds=1)).isoformat(),
        "date<": end.isoformat(),
    })
    manifest, samples = normalize_lap(
        lap, rows, args.session_key, args.driver_number,
        args.session_id, args.driver_id, args.lap_id,
    )
    return {"manifest": manifest, "samples": [sample.model_dump(mode="json") for sample in samples]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("session-key", "driver-number", "lap-number", "session-id", "driver-id", "lap-id"):
        parser.add_argument(f"--{option}", required=True, type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.session_key, args.driver_number, args.lap_number,
           args.session_id, args.driver_id, args.lap_id) <= 0:
        parser.error("All IDs and numbers must be positive")
    try:
        with httpx.Client(timeout=20) as client:
            payload = export_lap(client, args)
        encoded = json.dumps(payload, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
    except (httpx.HTTPError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(1, f"Export failed: {exc}\n")
    print(f"Exported {payload['manifest']['sample_count']} samples to {args.output}")


if __name__ == "__main__":
    main()
