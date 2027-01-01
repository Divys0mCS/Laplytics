"""Transactional import and bounded reads for processed historical sessions."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.weekend import HistoricalWeekendModel
from app.historical.weekend_csv import (CLASSIFICATION, MAX_LAPS, MAX_WEATHER, SESSION_NAMES,
                                        SOURCE, WeekendError, WeekendSession)


def save_sessions(db: Session, sessions: list[WeekendSession]):
    """Insert new scopes only. Exact repeat imports are idempotent.

    The caller owns the transaction. Conflicting input is rejected, not
    overwritten, keeping existing source provenance and comparisons intact.
    """
    outcomes = []
    for item in sessions:
        old = db.scalar(select(HistoricalWeekendModel).where(
            HistoricalWeekendModel.season == item.season,
            HistoricalWeekendModel.event == item.event,
            HistoricalWeekendModel.session == item.session))
        if old is not None:
            if (old.lap_sha256, old.weather_sha256) != (item.lap_sha256, item.weather_sha256):
                raise WeekendError("Existing session has different source fingerprint; no overwrite")
            outcomes.append(item.summary() | {"status": "unchanged"})
            continue
        db.add(HistoricalWeekendModel(season=item.season, event=item.event, session=item.session,
            lap_sha256=item.lap_sha256, weather_sha256=item.weather_sha256,
            summary=item.summary(), laps=item.laps, weather=item.weather))
        db.flush()
        outcomes.append(item.summary() | {"status": "inserted"})
    return outcomes


def _scope(query, season, event=None, session=None):
    for column, value in ((HistoricalWeekendModel.season, season),
                          (HistoricalWeekendModel.event, event),
                          (HistoricalWeekendModel.session, session)):
        if value is not None:
            query = query.where(column == value)
    return query


def catalog(db: Session, season, limit, offset, *, event=None, session=None):
    query = _scope(select(HistoricalWeekendModel.id, HistoricalWeekendModel.summary),
                   season, event, session)
    rows = db.execute(query.order_by(HistoricalWeekendModel.season.desc(),
                                    HistoricalWeekendModel.event, HistoricalWeekendModel.id)
                      .limit(limit + 1).offset(offset)).all()
    return {"sessions": [row.summary | {"id": row.id} for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


def detail(db: Session, session_id, driver=None, reference=None):
    item = db.get(HistoricalWeekendModel, session_id)
    if item is None:
        return None
    drivers = {}
    for lap in item.laps:
        entry = drivers.setdefault(lap["driver_code"], {"driver_code": lap["driver_code"],
            "driver_number": lap["driver_number"], "teams": set(), "lap_rows": 0})
        entry["teams"].add(lap["team"])
        entry["lap_rows"] += 1
    if any(d is not None and d not in drivers for d in (driver, reference)):
        raise WeekendError("Unknown driver in selected session")
    return {"summary": item.summary | {"id": item.id},
            "drivers": [entry | {"teams": sorted(entry["teams"])} for entry in drivers.values()],
            "laps": [r for r in item.laps if r["driver_code"] in {driver, reference}],
            "weather": item.weather}


MAX_COVERAGE_SESSIONS = 2000
COUNT_FIELDS = ("lap_rows", "timed_laps", "reported_accurate_laps", "weather_rows")


class CoverageLimit(WeekendError):
    """The requested scope exceeds the bounded coverage scan."""


def _summary_counts(summary):
    if (not isinstance(summary, dict) or summary.get("source") != SOURCE
            or summary.get("classification") != CLASSIFICATION
            or summary.get("raw_telemetry_available") is not False):
        raise WeekendError("Unrecognized processed session summary")
    counts = {name: summary.get(name) for name in COUNT_FIELDS}
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise WeekendError("Invalid stored coverage counts")
    laps, timed, accurate, weather = (counts[k] for k in COUNT_FIELDS)
    if not accurate <= timed <= laps <= MAX_LAPS or weather > MAX_WEATHER:
        raise WeekendError("Inconsistent stored coverage counts")
    return counts | {"missing_lap_times": laps - timed}


def coverage(db: Session, season=None, event=None, session=None):
    """Inventory imported scopes only; never infer a calendar or raw coverage.

    Only bounded summary columns are read, not the stored lap/weather arrays.
    A large corpus must be narrowed by season/event/session; no partial total
    is returned. Repeated driver IDs across sessions are not counted as unique
    people. Validity flags are source-reported, not independently certified.
    """
    stmt = _scope(select(HistoricalWeekendModel.season, HistoricalWeekendModel.event,
                         HistoricalWeekendModel.session, HistoricalWeekendModel.summary),
                  season, event, session)
    rows = db.execute(stmt.order_by(HistoricalWeekendModel.season.desc(),
                                    HistoricalWeekendModel.event,
                                    HistoricalWeekendModel.session)
                      .limit(MAX_COVERAGE_SESSIONS + 1)).all()
    if len(rows) > MAX_COVERAGE_SESSIONS:
        raise CoverageLimit("Coverage scope too large; select a season, event or session type")
    totals = {key: 0 for key in (*COUNT_FIELDS, "missing_lap_times")}
    groups = {}
    seasons = set()
    for row in rows:
        summary = row.summary
        counts = _summary_counts(summary)
        if ((summary.get("season"), summary.get("event"), summary.get("session"))
                != (row.season, row.event, row.session) or row.session not in SESSION_NAMES):
            raise WeekendError("Stored coverage scope mismatch")
        group = groups.setdefault((row.season, row.event),
            {"season": row.season, "event": row.event, "sessions": [],
             "totals": {key: 0 for key in totals}})
        seasons.add(row.season)
        group["sessions"].append(row.session)
        for key, value in counts.items():
            group["totals"][key] += value
            totals[key] += value
    for group in groups.values():
        group["sessions"].sort(key=SESSION_NAMES.index)
        group["totals"]["imported_sessions"] = len(group["sessions"])
    return {"classification": CLASSIFICATION, "source": SOURCE,
            "scope": {"season": season, "event": event, "session": session},
            "totals": totals | {"imported_sessions": len(rows), "imported_events": len(groups),
                                 "imported_seasons": len(seasons)},
            "events": list(groups.values()), "raw_telemetry_available": False,
            "calendar_coverage_verified": False}
