"""PostgreSQL migration and JSON persistence check on the isolated test DB."""
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import HistoricalWeekendModel
from app.historical.weekend_csv import WeekendSession
from app.historical.weekend_store import coverage, save_sessions


def test_processed_session_persisted_on_postgres():
    item = WeekendSession(2025, "Fictional GP", "Race",
        [{"driver_code":"AAA","lap_number":1,"lap_time_seconds":None,"accurate":False,
          "deleted":None,"generated":False}], [{"session_elapsed_seconds":60,"air_temp_c":None}],
        "a"*64, "b"*64)
    with SessionLocal.begin() as db:
        assert save_sessions(db,[item])[0]["status"]=="inserted"
    with SessionLocal.begin() as db:
        row=db.scalar(select(HistoricalWeekendModel))
        assert row.laps[0]["lap_time_seconds"] is None
        assert row.weather[0]["air_temp_c"] is None
        assert save_sessions(db,[item])[0]["status"]=="unchanged"
        report=coverage(db, season=2025, event="Fictional GP", session="Race")
        assert report["totals"]["imported_sessions"]==1
        assert report["totals"]["missing_lap_times"]==1
        assert report["raw_telemetry_available"] is False
