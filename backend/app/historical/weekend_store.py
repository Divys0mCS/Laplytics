"""Transactional import and bounded reads for processed historical sessions."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.weekend import HistoricalWeekendModel
from app.historical.weekend_csv import WeekendError, WeekendSession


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


def catalog(db: Session, season, limit, offset):
    query = select(HistoricalWeekendModel.id, HistoricalWeekendModel.summary)
    if season is not None:
        query = query.where(HistoricalWeekendModel.season == season)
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
