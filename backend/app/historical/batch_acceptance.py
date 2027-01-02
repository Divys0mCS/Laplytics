"""Private, disposable acceptance of an already prepared historical batch.

No configured database, HTTP listener, provider, or public application is opened.
The exact production repository functions exercise the selected inputs in a
SQLite database in memory, never proving PostgreSQL deployment or source rights.
"""
from collections import defaultdict
from math import ceil
from time import perf_counter

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database.models.processed_lap import ProcessedLapModel
from app.database.models.weekend import HistoricalWeekendModel
from app.historical.batch_import import BatchImportError
from app.historical.batch_store import apply_batch
from app.historical.processed_lap_store import catalog as trace_catalog, compare, session_catalog
from app.historical.weekend_store import catalog as weekend_catalog, coverage, detail


def _require(condition, message):
    if not condition:
        raise BatchImportError(message)


def _pages(fetch, field, expected):
    """Read small pages and validate exact pagination without loading arrays."""
    result = []
    offset = 0
    while True:
        page = fetch(offset)
        result.extend(page[field])
        _require(len(result) <= expected, "Catalog returned too many records")
        following = page["next_offset"]
        if following is None:
            break
        _require(type(following) is int and following > offset,
                 "Catalog cursor did not advance")
        offset = following
    _require(len(result) == expected, "Catalog coverage does not match prepared scope")
    return result


def verify_batch(batch):
    """Apply, repeat, verify storage and API-equivalent reads, then destroy DB."""
    timing = defaultdict(list)
    checks = {"weekend_details": 0, "processed_comparisons": 0, "round_trip_rows": 0,
              "metadata_pages": 0}
    started = perf_counter()

    def measured(kind, function, *args, **kwargs):
        start = perf_counter()
        result = function(*args, **kwargs)
        timing[kind].append((perf_counter() - start) * 1000)
        return result

    engine = create_engine("sqlite:///:memory:")
    try:
        HistoricalWeekendModel.__table__.create(engine)
        ProcessedLapModel.__table__.create(engine)
        for status in ("inserted", "unchanged"):
            with Session(engine) as db, db.begin():
                result = measured("apply_" + status, apply_batch, db, batch,
                                  expected_fingerprint=batch.fingerprint)
                _require(len(result["weekend"]) == len(batch.weekends)
                         and len(result["processed"]) == len(batch.processed)
                         and all(row["status"] == status for rows in result.values() for row in rows),
                         "Idempotent import did not match prepared records")
        with Session(engine) as db:
            _require(db.scalar(select(func.count()).select_from(HistoricalWeekendModel)) == len(batch.weekends)
                     and db.scalar(select(func.count()).select_from(ProcessedLapModel)) == len(batch.processed),
                     "Stored record counts changed after replay")
            expected_weekends = {(s.season, s.event, s.session): s for s in batch.weekends}
            expected_traces = {(s.provider_session_key, s.driver_code, s.lap_number): s for s in batch.processed}
            expected_sessions = {s.provider_session_key for s in batch.processed}
            counts = measured("coverage", coverage, db)
            # All coverage fields come from the existing repository, not an inferred race calendar.
            expected = batch.summary()["weekend"]
            for field in ("lap_rows", "timed_laps", "weather_rows",
                          "reported_accurate_laps", "missing_lap_times"):
                _require(counts["totals"][field] == expected[field], "Stored coverage differs")
            _require(counts["totals"]["imported_sessions"] == expected["sessions"]
                     and counts["totals"]["imported_events"] == expected["events"]
                     and counts["totals"]["imported_seasons"] == len(expected["seasons"]),
                     "Stored scope counts differ")
            def read_weekends(offset):
                checks["metadata_pages"] += 1
                return measured("weekend_catalog", weekend_catalog, db, None, 5, offset)
            weekends = _pages(read_weekends, "sessions", len(batch.weekends))
            for meta in weekends:
                item = expected_weekends[(meta["season"], meta["event"], meta["session"])]
                row = db.get(HistoricalWeekendModel, meta["id"])
                _require(row is not None and row.laps == item.laps and row.weather == item.weather
                         and row.lap_sha256 == item.lap_sha256 and row.weather_sha256 == item.weather_sha256,
                         "Stored historical rows or provenance differ")
                checks["round_trip_rows"] += len(item.laps) + len(item.weather)
                # Exercise representative real dashboard selection without treating a checkpoint
                # speed as a continuous trace or a missing reading as zero.
                drivers = sorted({lap["driver_code"] for lap in item.laps})[:2]
                selected = measured("weekend_detail", detail, db, meta["id"], drivers[0] if drivers else None,
                                    drivers[1] if len(drivers) > 1 else None)
                _require(selected["laps"] == [r for r in item.laps if r["driver_code"] in drivers]
                         and selected["weather"] == item.weather
                         and selected["summary"]["raw_telemetry_available"] is False,
                         "Weekend dashboard selection differs")
                checks["weekend_details"] += 1
            def read_sessions(offset):
                checks["metadata_pages"] += 1
                return measured("processed_sessions", session_catalog, db, None, 5, offset)
            sessions = _pages(read_sessions, "sessions", len(expected_sessions))
            _require({s["provider_session_key"] for s in sessions} == expected_sessions,
                     "Processed session catalog differs")
            def read_traces(offset):
                checks["metadata_pages"] += 1
                return measured("processed_catalog", trace_catalog, db, None, None, 5, offset)
            traces = _pages(read_traces, "laps", len(batch.processed))
            by_session = defaultdict(list)
            for meta in traces:
                item = expected_traces[(meta["provider_session_key"], meta["driver_code"], meta["lap_number"])]
                row = db.get(ProcessedLapModel, meta["id"])
                _require(row is not None and row.samples == item.samples and row.fingerprint == item.fingerprint,
                         "Stored processed trace or provenance differs")
                checks["round_trip_rows"] += item.summary["sample_count"]
                by_session[item.provider_session_key].append((meta["id"], item))
            for entries in by_session.values():
                # Exercise every lap; when available compare against another lap in the same source session.
                for i, (record_id, item) in enumerate(entries):
                    reference = entries[(i + 1) % len(entries)] if len(entries) > 1 else None
                    selected = measured("processed_compare", compare, db, record_id,
                                        reference[0] if reference else None)
                    _require(selected["raw_telemetry_available"] is False
                             and selected["alignment"] == "source_relative_time_seconds"
                             and selected["primary"]["samples"] == item.samples
                             and (selected["reference"]["samples"] == reference[1].samples
                                  if reference else selected["reference"] is None),
                             "Processed dashboard comparison differs")
                    checks["processed_comparisons"] += 1
    finally:
        engine.dispose()

    return {"classification": "private_disposable_historical_acceptance",
            "passed": True, "batch": batch.summary(), "checks": checks,
            "repeat_import_unchanged": True, "configured_database_used": False,
            "public_release_approved": False, "raw_telemetry_available": False,
            "wall_seconds": round(perf_counter() - started, 3),
            "local_repository_latency_ms": {
                kind: {"count": len(values), "p95": round(sorted(values)[ceil(.95 * len(values)) - 1], 3)}
                for kind, values in sorted(timing.items())},
            "limitations": ["Private in-memory SQLite only; no production database, browser or network traffic.",
                            "Repository function timings are not public API latency.",
                            "No calendar completeness, source-rights, cross-source identity or raw-feed proof."]}
