"""Chronological chunked session processing with a virtual receipt clock, no network."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
import tracemalloc

from app.live.staging.corpus import CorpusSample, load_sample
from app.live.staging.state import StageState
from app.live.staging.transport import Packet
from app.live.contracts import CarChannels, LiveObservation
from app.live.staging.archive_quality import CAR_FIELDS

MAX_CHUNKS = 24
MAX_RECORDS = 1_200_000
MAX_SESSION_SECONDS = 21600


def review_session_chunks(directories, *, confirm_private_authorization, env=None):
    """Review selected-manifest coverage using one bounded archive chunk at a time."""
    directories = tuple(Path(p) for p in directories)
    if not 1 <= len(directories) <= MAX_CHUNKS or len({p.resolve() for p in directories}) != len(directories):
        raise ValueError("One to 24 distinct chronological chunks required")
    if tracemalloc.is_tracing():
        raise ValueError("Standalone memory measurement required")
    clock = datetime.now(timezone.utc)
    state = None
    config = None
    total = 0
    first = last = None
    driver_series = defaultdict(lambda: {"samples":0, "complete":0, "first":None, "last":None, "max_gap_s":0.0})
    snapshot_checks = max_trace = 0
    bucket = None
    started = perf_counter()
    tracemalloc.start()
    try:
        for directory in directories:
            current_config, packets = load_sample(CorpusSample(1, directory),
                confirm_private_authorization=confirm_private_authorization, env=env)
            if config is None:
                config = current_config
                session = config.manifest.session
                if (session.ends_at-session.starts_at).total_seconds() > MAX_SESSION_SECONDS:
                    raise ValueError("Declared session exceeds six hours")
                state = StageState(config)
                state.report.status = "streaming"
                selected = min(config.manifest.driver_numbers)
            elif current_config.manifest != config.manifest:
                raise ValueError("Chunks must share the exact session and selected driver manifest")
            if last is not None and packets[0].observed_at <= last:
                raise ValueError("Chunks overlap or are not strictly chronological")
            if first is None:
                first = packets[0].observed_at
            if total + len(packets) > MAX_RECORDS:
                raise ValueError("Full-session record budget exceeded")
            for row in packets:
                total += 1
                last = row.observed_at
                receipt = clock + (last-first)
                state.report.received += 1
                consumed = state.consume(Packet(row.topic, row.payload, receipt))
                observation = consumed.observation
                if consumed.disposition == "accepted" and isinstance(observation, LiveObservation):
                    topic = observation.channels.kind
                    series = driver_series[(observation.driver_number, topic)]
                    if series["last"] is not None:
                        series["max_gap_s"] = max(series["max_gap_s"], (last-series["last"]).total_seconds())
                    else:
                        series["first"] = last
                    series["last"] = last
                    series["samples"] += 1
                    if isinstance(observation.channels, CarChannels):
                        series["complete"] += all(getattr(observation.channels, f) is not None for f in CAR_FIELDS)
                current_bucket = int((last-first).total_seconds()//10)
                if current_bucket != bucket:
                    snap = state.snapshot(selected, now=receipt)
                    max_trace = max(max_trace, len(snap["trace"]))
                    snapshot_checks += 1
                    bucket = current_bucket
            del packets
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    if state is None or first is None:
        raise ValueError("No session packets")
    state.report.status = "completed"
    session = config.manifest.session
    summaries = []
    for driver in sorted(config.manifest.driver_numbers):
        row = {"driver_number": driver}
        for topic in ("car_data", "location"):
            series = driver_series[(driver, topic)]
            lead = (series["first"]-session.starts_at).total_seconds() if series["first"] else None
            trail = (session.ends_at-series["last"]).total_seconds() if series["last"] else None
            adequate = (series["samples"] >= 2 and lead is not None and lead <= 5 and trail <= 5
                        and series["max_gap_s"] <= 2 and
                        (topic != "car_data" or series["complete"]/series["samples"] >= .9))
            row[topic] = {"samples": series["samples"], "leading_gap_s": lead, "trailing_gap_s": trail,
                          "max_gap_s": series["max_gap_s"] if series["samples"] >= 2 else None,
                          "complete_samples": series["complete"] if topic == "car_data" else None,
                          "coverage_adequate": adequate}
        summaries.append(row)
    accounting = total == state.accepted + state.duplicates + state.conflicts + state.stale
    passed = accounting and not state.conflicts and not state.stale and all(
        row[topic]["coverage_adequate"] for row in summaries for topic in ("car_data", "location"))
    return {"classification": "private_chunked_historical_session_review",
            "assessment": "selected_manifest_full_window_passed" if passed else "excerpt_or_coverage_limited",
            "session_key": session.session_key, "declared_duration_s": (session.ends_at-session.starts_at).total_seconds(),
            "observed_span_s": (last-first).total_seconds(), "chunks": len(directories), "records_received": total,
            "accepted": state.accepted, "duplicates": state.duplicates, "conflicts": state.conflicts, "stale": state.stale,
            "accounting_passed": accounting, "drivers": summaries, "snapshots_checked": snapshot_checks,
            "max_selected_trace_samples": max_trace, "peak_traced_python_bytes_including_chunk_load": peak,
            "processing_wall_seconds": perf_counter()-started, "virtual_receipt_clock": True,
            "all_race_entrants_verified": False, "actual_wall_clock_session_verified": False,
            "original_provider_receipts_verified": False, "production_live_enabled": False}
