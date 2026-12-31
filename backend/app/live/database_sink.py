"""Transactional, idempotent database persistence for normalized observations."""
import asyncio
from collections.abc import Sequence
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.database.models.live_observation import LiveObservationModel, LiveSessionModel
from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest
from app.live.ingestion import BatchResult
from app.live.memory_sink import evidence


class DatabaseSink:
    persistent = True

    def __init__(self, session_factory, manifest: SessionManifest):
        self.session_factory = session_factory
        self.manifest = manifest

    async def write_batch(self, events: Sequence[LiveObservation]) -> BatchResult:
        # Use the existing synchronous SQLAlchemy driver on a worker thread.
        return await asyncio.to_thread(self._write, tuple(events))

    def _write(self, events: Sequence[LiveObservation]) -> BatchResult:
        if not events:
            return BatchResult()
        manifest = self.manifest
        key = manifest.session.source, manifest.session.session_key
        drivers = manifest.driver_numbers
        for event in events:
            if (event.source, event.session_key) != key or event.driver_number not in drivers:
                raise ValueError("Observation outside persisted manifest")
        # JSON canonicalization preserves UTC-normalized source observations.
        doc = manifest.model_dump(mode="json")
        inserted = duplicates = conflicts = 0
        with self.session_factory() as db, db.begin():
            dialect = db.get_bind().dialect.name
            if dialect not in {"postgresql", "sqlite"}:
                raise RuntimeError("Unsupported live storage database")
            insert = pg_insert if dialect == "postgresql" else sqlite_insert
            db.execute(insert(LiveSessionModel).values(source=key[0], session_key=key[1], manifest=doc)
                       .on_conflict_do_nothing(index_elements=["source", "session_key"]))
            session = db.get(LiveSessionModel, key)
            if session.manifest != doc:
                raise ValueError("Conflicting persisted session manifest")
            for event in events:
                values = dict(record_id=event.record_id, source=event.source,
                    session_key=event.session_key, driver_number=event.driver_number,
                    topic=event.channels.kind, observed_at=event.observed_at,
                    received_at=event.received_at, evidence=evidence(event))
                stmt = insert(LiveObservationModel).values(**values).on_conflict_do_nothing(index_elements=["record_id"]).returning(LiveObservationModel.record_id)
                if db.execute(stmt).scalar_one_or_none() is not None:
                    inserted += 1
                elif db.get(LiveObservationModel, event.record_id).evidence == values["evidence"]:
                    duplicates += 1
                else:
                    conflicts += 1
        return BatchResult(inserted, duplicates, conflicts)
