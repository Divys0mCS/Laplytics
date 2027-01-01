"""Transactional private processed-trace access, isolated from raw observations."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.processed_lap import ProcessedLapModel
from app.historical.processed_laps import CLASSIFICATION, SOURCE, ProcessedLapError

SCOPE_FIELDS = ("season", "event", "session", "provider_session_key",
                "provider_meeting_key", "provider_circuit_key")
IDENTITY_FIELDS = (*SCOPE_FIELDS, "driver_code", "driver_number", "lap_number")


def session_scope(item):
    return tuple(getattr(item, name) for name in SCOPE_FIELDS)


def save_laps(db: Session, items):
    if not items or len({session_scope(item) for item in items}) != 1:
        raise ProcessedLapError("Import must describe one source session")
    first = items[0]
    known = db.execute(
        select(*(getattr(ProcessedLapModel, field) for field in (*SCOPE_FIELDS, "driver_code", "driver_number")))
        .where(ProcessedLapModel.provider_session_key == first.provider_session_key)
        .distinct().limit(101)
    ).all()
    codes, numbers = {}, {}
    if len(known) > 100:
        raise ProcessedLapError("Too many stored source identities")
    for row in (*known, *items):
        if session_scope(row) != session_scope(first):
            raise ProcessedLapError("Stored source session metadata conflicts")
        code, number = row.driver_code, row.driver_number
        if codes.setdefault(code, number) != number or numbers.setdefault(number, code) != code:
            raise ProcessedLapError("Stored driver identity conflicts")
    if len(codes) > 100:
        raise ProcessedLapError("Too many source identities")
    outcomes = []
    for item in items:
        old = db.scalar(select(ProcessedLapModel).where(
            ProcessedLapModel.provider_session_key == item.provider_session_key,
            ProcessedLapModel.driver_code == item.driver_code,
            ProcessedLapModel.lap_number == item.lap_number))
        if old is not None:
            if old.fingerprint != item.fingerprint or any(
                    getattr(old, field) != getattr(item, field) for field in IDENTITY_FIELDS):
                raise ProcessedLapError("Existing processed lap has a conflicting source fingerprint")
            outcomes.append(item.summary | {"status":"unchanged", "id":old.id})
            continue
        new = ProcessedLapModel(**{field:getattr(item, field) for field in IDENTITY_FIELDS},
            fingerprint=item.fingerprint, summary=item.summary, samples=item.samples)
        db.add(new)
        db.flush()
        outcomes.append(item.summary | {"status":"inserted", "id":new.id})
    return outcomes


def session_catalog(db, season=None, limit=40, offset=0):
    """Metadata only: scope inventory without loading any sample arrays."""
    columns = [getattr(ProcessedLapModel, field) for field in SCOPE_FIELDS]
    stmt = select(*columns, func.count().label("lap_count"),
                  func.count(func.distinct(ProcessedLapModel.driver_code)).label("driver_count"))
    if season is not None:
        stmt = stmt.where(ProcessedLapModel.season == season)
    rows = db.execute(stmt.group_by(*columns).order_by(
        ProcessedLapModel.season.desc(), ProcessedLapModel.event,
        ProcessedLapModel.provider_session_key, ProcessedLapModel.session,
        ProcessedLapModel.provider_meeting_key, ProcessedLapModel.provider_circuit_key
    ).limit(limit+1).offset(offset)).mappings().all()
    return {"classification":CLASSIFICATION, "source":SOURCE, "raw_telemetry_available":False,
            "sessions":[dict(row) for row in rows[:limit]],
            "next_offset":offset+limit if len(rows)>limit and offset+limit<=10000 else None}


def catalog(db, season=None, provider_session_key=None, limit=40, offset=0):
    stmt = select(ProcessedLapModel.id, ProcessedLapModel.summary)
    if season is not None:
        stmt = stmt.where(ProcessedLapModel.season == season)
    if provider_session_key is not None:
        stmt = stmt.where(ProcessedLapModel.provider_session_key == provider_session_key)
    rows = db.execute(stmt.order_by(ProcessedLapModel.season.desc(), ProcessedLapModel.event,
        ProcessedLapModel.provider_session_key, ProcessedLapModel.driver_code, ProcessedLapModel.lap_number)
        .limit(limit+1).offset(offset)).all()
    return {"classification":CLASSIFICATION,"source":SOURCE,"raw_telemetry_available":False,
            "laps":[r.summary | {"id":r.id} for r in rows[:limit]],
            "next_offset":offset+limit if len(rows)>limit and offset+limit<=10000 else None}


def compare(db, primary_id, reference_id=None):
    primary = db.get(ProcessedLapModel, primary_id)
    reference = db.get(ProcessedLapModel, reference_id) if reference_id is not None else None
    if primary is None or (reference_id is not None and reference is None):
        return None
    if reference is not None and (primary.id == reference.id or session_scope(primary) != session_scope(reference)):
        raise ProcessedLapError("Choose two different laps in the same source session")
    def row(item):
        if item.summary.get("classification") != CLASSIFICATION or item.summary.get("raw_telemetry_available") is not False:
            raise ProcessedLapError("Stored source classification is invalid")
        return {"summary":item.summary | {"id":item.id},"samples":item.samples}
    return {"classification":CLASSIFICATION,"source":SOURCE,"raw_telemetry_available":False,
            "alignment":"source_relative_time_seconds","primary":row(primary),
            "reference":row(reference) if reference is not None else None}
