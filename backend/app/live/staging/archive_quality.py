"""Aggregate archive integrity and measurement coverage, not source accuracy certification."""
from collections import defaultdict
from datetime import datetime, timezone
from statistics import median

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.normalize import normalize_packet, PositionReport
from app.live.staging.transport import Packet

CAR_FIELDS = ("speed_kph", "throttle_pct", "brake_active", "gear", "rpm")
# Conservative diagnostic envelopes, not provider specifications or physics proof.
PLAUSIBILITY = {"speed_kph": (0, 400), "throttle_pct": (0, 100),
                "gear": (0, 8), "rpm": (0, 20_000)}


def inspect_archive(config: StageConfig, packets, *, now=None):
    """Count unique independently timed observations; never fill missing data."""
    if config.mode != SourceMode.REPLAY or not packets:
        raise ValueError("Historical replay archive required")
    now = now or datetime.now(timezone.utc)
    config.require(now=now)
    grouped = defaultdict(list)
    unique = {}
    duplicates = conflicts = 0
    for row in packets:
        item = normalize_packet(Packet(row.topic, row.payload, now), config.manifest)
        if isinstance(item, PositionReport):
            driver, channels = item.driver, {"position": item.position}
        else:
            driver, channels = item.driver_number, item.channels.model_dump(exclude={"kind"})
        key = (driver, row.topic, item.observed_at)
        if key in unique:
            if unique[key] == channels:
                duplicates += 1
            else:
                conflicts += 1
            continue
        unique[key] = channels
        grouped[(driver, row.topic)].append((item.observed_at, channels))
    first = min(row.observed_at for row in packets)
    last = max(row.observed_at for row in packets)
    span = (last-first).total_seconds()
    result = []
    for driver in sorted(config.manifest.driver_numbers):
        entry = {"driver_number": driver}
        for topic in ("car_data", "location", "position"):
            rows = sorted(grouped[(driver, "v1/"+topic)], key=lambda r: r[0])
            times = [r[0] for r in rows]
            gaps = [(b-a).total_seconds() for a, b in zip(times, times[1:])]
            summary = {"samples": len(rows), "median_interval_s": median(gaps) if gaps else None,
                       "max_gap_s": max(gaps, default=None),
                       "leading_gap_s": (times[0]-first).total_seconds() if times else None,
                       "trailing_gap_s": (last-times[-1]).total_seconds() if times else None}
            if topic == "car_data":
                fields = {}
                for field in CAR_FIELDS:
                    observed = [channels[field] for _, channels in rows if channels.get(field) is not None]
                    outside = sum(not PLAUSIBILITY[field][0] <= v <= PLAUSIBILITY[field][1] for v in observed) if field in PLAUSIBILITY else 0
                    fields[field] = {"present": len(observed), "missing": len(rows)-len(observed),
                                     "outside_diagnostic_envelope": outside}
                summary.update(channels=fields, complete_samples=sum(all(channels.get(f) is not None for f in CAR_FIELDS)
                                                                      for _, channels in rows))
            entry[topic] = summary
        result.append(entry)
    def adequate(series):
        return (series["samples"] >= 2 and series["max_gap_s"] <= 2 and
                series["leading_gap_s"] <= 5 and series["trailing_gap_s"] <= 5)
    ok = (span >= 10 and conflicts == 0 and all(
        adequate(entry["car_data"]) and adequate(entry["location"]) and
        entry["car_data"]["complete_samples"]/entry["car_data"]["samples"] >= .9 and
        not any(f["outside_diagnostic_envelope"] for f in entry["car_data"]["channels"].values())
        for entry in result))
    return {"classification": "private_historical_archive", "assessment": "coverage_passed" if ok else "coverage_limited",
            "observed_span_s": span, "raw_records": len(packets), "unique_records": len(unique),
            "duplicates": duplicates, "conflicts": conflicts, "drivers": result,
            "expected_drivers": len(result), "source_accuracy_verified": False,
            "original_receipt_verified": False, "production_live_enabled": False, "real_ml_enabled": False}
