"""Stored-scope coverage only: original fictional metadata, no external data."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import HistoricalWeekendModel
from app.historical import weekend_store
from app.historical.weekend_csv import WeekendSession
from app.main import app


def sample(season, event_name, session):
    return WeekendSession(season, event_name, session, [
        {"driver_code": "AAA", "lap_time_seconds": 90, "accurate": True,
         "deleted": False, "generated": False},
        {"driver_code": "BBB", "lap_time_seconds": 91, "accurate": None,
         "deleted": None, "generated": False},
        {"driver_code": "AAA", "lap_time_seconds": None, "accurate": False,
         "deleted": False, "generated": False},
    ], [{"session_elapsed_seconds": 60}], "a"*64, "b"*64)


@pytest.fixture
def db_client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    fixtures = [sample(2025, "Fictional GP", "Race"),
                sample(2025, "Fictional GP", "Practice 1"),
                sample(2025, "Other GP", "Race"),
                sample(2026, "Fictional GP", "Qualifying")]
    with Session(engine) as db, db.begin():
        weekend_store.save_sessions(db, fixtures)
        weekend_store.save_sessions(db, fixtures)  # unchanged scopes, no double count

    def override():
        with Session(engine) as db:
            yield db
    monkeypatch.setitem(app.dependency_overrides, get_db, override)
    monkeypatch.setattr(settings,"environment","test")
    monkeypatch.setattr(settings,"enable_private_weekend_history",True)
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


COVERAGE = "/api/v1/weekend-history/coverage"
SESSIONS = "/api/v1/weekend-history/sessions"


def test_complete_scope_counts_and_provenance(db_client):
    client, engine = db_client
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def record(connection, cursor, statement, parameters, context, many):
        statements.append(statement.lower())

    response = client.get(COVERAGE)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assert result["classification"] == "processed_lap_weather"
    assert result["raw_telemetry_available"] is False
    assert result["calendar_coverage_verified"] is False
    assert result["totals"] == {"imported_seasons":2, "imported_events":3,
        "imported_sessions":4, "lap_rows":12,"timed_laps":8,"missing_lap_times":4,
        "reported_accurate_laps":4,"weather_rows":4}
    assert [(r["season"],r["event"],r["sessions"]) for r in result["events"]] == [
        (2026,"Fictional GP",["Qualifying"]),
        (2025,"Fictional GP",["Practice 1","Race"]),
        (2025,"Other GP",["Race"])]
    assert result["events"][1]["totals"]["reported_accurate_laps"] == 2
    assert statements and all("historical_weekend_sessions.laps" not in s and
                              "historical_weekend_sessions.weather" not in s
                              for s in statements)


def test_exact_filters_catalog_pagination_and_empty_scope(db_client):
    client,_=db_client
    params={"season":2025,"event":"Fictional GP"}
    report=client.get(COVERAGE,params=params).json()
    assert report["totals"]["imported_sessions"] == 2
    assert report["totals"]["lap_rows"] == 6
    page=client.get(SESSIONS,params=params|{"limit":1}).json()
    assert len(page["sessions"])==1 and page["next_offset"]==1
    page2=client.get(SESSIONS,params=params|{"offset":1,"limit":1}).json()
    assert page2["sessions"][0]["id"]!=page["sessions"][0]["id"]
    assert page2["next_offset"] is None
    race=client.get(SESSIONS,params=params|{"session":"Race"}).json()
    assert [x["session"] for x in race["sessions"]]==["Race"]
    selected=client.get(COVERAGE,params=params|{"session":"Race"}).json()
    assert selected["totals"]["imported_sessions"]==1
    empty=client.get(COVERAGE,params={"event":"Missing GP"}).json()
    assert empty["events"]==[] and all(n==0 for n in empty["totals"].values())
    for endpoint in [COVERAGE,SESSIONS]:
        for query in [{"event":"../path"},{"season":1900},{"session":"Not a session"}]:
            assert client.get(endpoint,params=query).status_code==422


def test_bound_fails_closed_and_gate(db_client, monkeypatch):
    client,_=db_client
    monkeypatch.setattr(weekend_store,"MAX_COVERAGE_SESSIONS",2)
    response=client.get(COVERAGE)
    assert response.status_code==422 and "totals" not in response.json()
    assert client.get(COVERAGE,params={"season":2026}).json()["totals"]["imported_sessions"]==1
    monkeypatch.setattr(settings,"enable_private_weekend_history",False)
    assert client.get(COVERAGE).status_code==404
    monkeypatch.setattr(settings,"enable_private_weekend_history",True)
    monkeypatch.setattr(settings,"environment","production")
    assert client.get(COVERAGE).status_code==404


@pytest.mark.parametrize("changed",[
    {"timed_laps": 4}, {"reported_accurate_laps": True}, {"lap_rows": -1},
    {"raw_telemetry_available": True}, {"season": 2024}, {"classification":"provider"}
])
def test_corrupt_summary_never_produces_totals(db_client, changed):
    client,engine=db_client
    with Session(engine) as db,db.begin():
        row=db.scalar(select(HistoricalWeekendModel))
        row.summary=row.summary|changed
        flag_modified(row, "summary")  # JSON equality treats True and 1 as equal.
    response=client.get(COVERAGE)
    assert response.status_code==500 and "totals" not in response.json()
    assert response.headers["Cache-Control"]=="no-store"
