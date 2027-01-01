"""Private, disposable demo database for concurrent pit-wall acceptance reads."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.database.base import Base
from scripts.import_telemetry import load_traces, store_traces
from scripts.seed_historic_data import load_plan, seed


DATA = Path(__file__).resolve().parents[2] / "data" / "sample"


@contextmanager
def pitwall_demo_engine():
    # Explorer requests both lap traces in parallel. A StaticPool-backed
    # in-memory SQLite database would share one DBAPI connection across the
    # ASGI worker threads. Use a private file with an independent connection
    # per checkout instead, including after the browser reloads.
    with TemporaryDirectory(prefix="laplytics-pitwall-") as directory:
        url = URL.create("sqlite", database=str(Path(directory) / "demo.sqlite3"))
        engine = create_engine(url, poolclass=NullPool,
                               connect_args={"check_same_thread": False})
        try:
            Base.metadata.create_all(engine)
            with Session(engine) as db, db.begin():
                seed(db, load_plan(DATA / "sample_laps.csv", 2024, 10, ["RACE"]))
                store_traces(db, load_traces(DATA / "historical_demo_traces.csv"),
                             season=2024, round_number=10, session_type="RACE",
                             source="Synthetic demo")
            yield engine
        finally:
            engine.dispose()
