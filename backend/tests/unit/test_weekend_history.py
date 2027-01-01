"""Original fictional lap and weather fixtures; no external source material."""
import csv
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import HistoricalWeekendModel
from app.historical.weekend_csv import WeekendError, parse_session
from app.historical.weekend_store import save_sessions
from app.main import app
from scripts.import_weekend_history import main

LAP = {"Driver":"AAA", "DriverNumber":"11", "Team":"Example", "LapNumber":"1",
       "LapTimeSeconds":"90.5", "LapTime":"0 days 00:01:30.500000", "LapTime_in_seconds":"90.5",
       "Sector1Time":"30.0","Sector2Time":"30.0","Sector3Time":"30.5",
       "Time":"0 days 00:03:00.500000","LapStartTime":"90",
       "Deleted":"False","IsAccurate":"True","FastF1Generated":"False",
       "SpeedST":"280","Compound":"HARD","WeatherTime":"60"}
WEATHER = {"Time":"0 days 00:01:00.000000","AirTemp":"21","TrackTemp":"31",
           "Humidity":"60","Pressure":"1002","Rainfall":"False","WindDirection":"10","WindSpeed":"2"}


def write(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def example(root, session="Race", laps=None, weather=None):
    prefix = "2025-Fictional GP-" + session
    write(root / (prefix + ".csv"), laps if laps is not None else [
        LAP, LAP | {"LapNumber":"2", "LapTimeSeconds":"", "LapTime":"", "LapTime_in_seconds":"",
                     "Sector1Time":"", "Deleted":"", "IsAccurate":"False"},
        LAP | {"Driver":"BBB","DriverNumber":"22","Team":"Example Two","LapTimeSeconds":"91.5",
               "LapTime":"91.5","LapTime_in_seconds":"91.5"}])
    write(root / (prefix + "-weather.csv"), weather if weather is not None else [
        WEATHER, WEATHER | {"Time":"120", "TrackTemp":"", "Rainfall":"True"}])
    return parse_session(root,2025,"Fictional GP",session)


def test_parse_preserves_missing_timing_weather_and_quality(tmp_path):
    session=example(tmp_path)
    assert session.summary()["lap_rows"]==3 and session.summary()["timed_laps"]==2
    assert session.summary()["raw_telemetry_available"] is False
    assert session.summary()["reported_accurate_laps"]==2
    assert session.laps[1]["lap_time_seconds"] is None and session.laps[1]["deleted"] is None
    assert session.laps[1]["sector_1_seconds"] is None
    assert session.weather[1]["track_temp_c"] is None and session.weather[1]["rainfall"] is True
    assert len(session.lap_sha256)==64
    assert session.laps[0]["speed_trap_kph"]==280
    assert session.laps[0]["reported_weather"]["air_temp_c"] is None


@pytest.mark.parametrize("changes", [
    {"LapTime_in_seconds":"99"}, {"DriverNumber":"x"}, {"SpeedST":"nan"},
    {"LapNumber":"1.2"}, {"Deleted":"maybe"}, {"Sector1Time":"-1"}, {"Time":"0 days 00:72:12"},
])
def test_reject_invalid_or_conflicting_values(tmp_path,changes):
    with pytest.raises(WeekendError):
        example(tmp_path,laps=[LAP|changes])


def test_conflicting_identity_duplicate_lap_and_weather_rejected(tmp_path):
    for laps in [[LAP,LAP],[LAP,LAP|{"LapNumber":"2","DriverNumber":"99"}],
                 [LAP,LAP|{"Driver":"BBB"}]]:
        with pytest.raises(WeekendError,match="identity|Duplicate"):
            example(tmp_path,laps=laps)
    with pytest.raises(WeekendError,match="strictly increasing"):
        example(tmp_path,weather=[WEATHER, WEATHER])
    with pytest.raises(WeekendError):
        parse_session(tmp_path,2025,"../Fictional GP","Race")


def test_import_atomic_idempotent_api_and_private_gate(tmp_path, monkeypatch):
    first=example(tmp_path)
    another=example(tmp_path,session="Qualifying")
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    with Session(engine) as db,db.begin():
        assert [r["status"] for r in save_sessions(db,[first,another])]==["inserted","inserted"]
        assert [r["status"] for r in save_sessions(db,[first,another])]==["unchanged","unchanged"]
    third=example(tmp_path,session="Practice 1")
    with pytest.raises(WeekendError,match="fingerprint"):
        with Session(engine) as db,db.begin():
            save_sessions(db,[third,replace(first,lap_sha256="a"*64)])
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(HistoricalWeekendModel))==2

    def db_override():
        with Session(engine) as db:
            yield db
    monkeypatch.setitem(app.dependency_overrides,get_db,db_override)
    monkeypatch.setattr(settings,"environment","test")
    monkeypatch.setattr(settings,"enable_private_weekend_history",False)
    with TestClient(app) as client:
        url="/api/v1/weekend-history/sessions"
        assert client.get(url).status_code==404
        monkeypatch.setattr(settings,"enable_private_weekend_history",True)
        response=client.get(url,params={"limit":1})
        assert response.status_code==200 and response.headers["Cache-Control"]=="no-store"
        result=response.json()
        assert result["next_offset"]==1
        item=result["sessions"][0]
        path=f"{url}/{item['id']}"
        assert client.get(path).json()["laps"]==[]
        selected=client.get(path,params={"driver":"AAA","reference":"BBB"}).json()
        assert len(selected["laps"])==3 and len(selected["weather"])==2
        assert client.get(path,params={"driver":"XXX"}).status_code==404
        assert client.get(url,params={"season":2026}).json()["sessions"]==[]
        assert client.get("/weekend.html").status_code==200
        monkeypatch.setattr(settings,"environment","production")
        assert client.get(url).status_code==404
    engine.dispose()


def test_cli_validates_without_database_and_requires_authorization(tmp_path,capsys):
    example(tmp_path)
    args=["--directory",str(tmp_path),"--season","2025","--event","Fictional GP","--session","Race"]
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code==2
    assert main(args+["--confirm-private-authorization"])==0
    assert '"status": "validated"' in capsys.readouterr().out
