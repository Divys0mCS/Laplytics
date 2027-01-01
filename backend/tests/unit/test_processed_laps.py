"""Processed JSON tests: original fictional archives only, no network."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import ProcessedLapModel, LapTraceModel, LiveObservationModel
from app.historical import processed_laps
from app.historical.processed_lap_store import save_laps
from app.historical.processed_laps import read_processed_laps, ProcessedLapError
from app.main import app
from scripts.import_processed_laps import main
from tests.fixtures.processed_lap_files import fixture, change, ENV, write


def read(root, *selections):
    return read_processed_laps(root,selections,confirm_private_authorization=True,env=ENV)


def test_preserves_relative_time_null_zero_and_binary_brake(tmp_path):
    root=fixture(tmp_path)
    a,b=read(root,"AAA:1","BBB:2")
    assert a.samples=={"time_s":[-.1,0,.25,2],"speed_kph":[120,130,None,140],
        "throttle_pct":[0,40,None,80],"brake_active":[True,False,None,False],
        "gear":[3,3,4,4],"rpm":[5000,5200,5300,5500]}
    assert a.summary["first_time_s"]==-.1 and a.summary["max_gap_s"]==1.75
    assert a.summary["missing"]["speed_kph"]==1
    assert a.summary["raw_telemetry_available"] is False
    assert a.summary["independent_observation_timestamps_verified"] is False
    assert a.summary["full_session_coverage_verified"] is False
    assert a.summary["source_timing_anchor_available"] is True
    assert a.fingerprint==read(root,"BBB:2","AAA:1")[1].fingerprint==read(root,"AAA:1")[0].fingerprint
    assert a.fingerprint!=b.fingerprint
    assert "Date" not in a.samples and "x" not in a.samples
    assert str(root) not in json.dumps(a.summary)
    assert ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"] not in json.dumps(a.summary)


@pytest.mark.parametrize("selection",[
    (),("AAA:1","AAA:1"),("AAA:01",),("AAA:0",),("AAA:151",),
    ("AAA:3",),("CCC:1",),("AAA:4",),("../:1",),("AAA:١",),
])
def test_invalid_or_missing_selection_rejects(tmp_path,selection):
    with pytest.raises((ValueError,OSError)):
        read(fixture(tmp_path),*selection)


@pytest.mark.parametrize("updates",[
    {"speed":[120,130,140,401]}, {"time":[0,0,.1,.2]},
    {"throttle":[0,40,50]}, {"gear":[3,3,4,4.5]}, {"brake":[1,0,2,0]},
    {"time":[0,1,2,99999]}, {"dataKey":"wrong"},
    {"speed":[1,2,3,"bad"]}, {"time":[0,1,2,"None"]},
])
def test_bad_channels_reject_entire_batch(tmp_path,updates):
    root=fixture(tmp_path)
    change(root/"BBB"/"2_tel.json",**updates)
    with pytest.raises(ValueError):
        read(root,"AAA:1","BBB:2")


def test_authorization_path_limits_and_metadata(tmp_path,monkeypatch):
    root=fixture(tmp_path)
    with pytest.raises(ProcessedLapError,match="authorized"):
        read_processed_laps(root,["AAA:1"],confirm_private_authorization=False,env=ENV)
    with pytest.raises(ProcessedLapError,match="authorized"):
        read_processed_laps(root,["AAA:1"],confirm_private_authorization=True,env={})
    monkeypatch.setattr(processed_laps,"MAX_SELECTED_SAMPLES",7)
    with pytest.raises(ProcessedLapError,match="budget"):
        read(root,"AAA:1","BBB:2")
    path=root/"AAA"/"1_tel.json"
    path.unlink()
    path.symlink_to(root/"BBB"/"1_tel.json")
    with pytest.raises(ValueError,match="Symlink"):
        read(root,"AAA:1")
    path.unlink()
    root=fixture(root)
    info=json.loads((root/"session_info.json").read_text())
    info["session_status"]["Status"][-1]="Started"
    write(root/"session_info.json",info)
    with pytest.raises(ProcessedLapError,match="finished"):
        read(root,"AAA:1")


@pytest.fixture
def store():
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_atomic_idempotent_isolated_store(tmp_path,store):
    root=fixture(tmp_path)
    a,b=read(root,"AAA:1","BBB:2")
    with Session(store) as db,db.begin():
        assert save_laps(db,[a])[0]["status"]=="inserted"
        assert save_laps(db,[a])[0]["status"]=="unchanged"
    change(root/"AAA"/"1_tel.json",speed=[120,132,None,140])
    altered=read(root,"AAA:1")[0]
    assert altered.fingerprint!=a.fingerprint
    with pytest.raises(ProcessedLapError,match="fingerprint"):
        with Session(store) as db,db.begin():
            save_laps(db,[b,altered])
    for conflicting in (replace(b,event="Other Event"),replace(b,driver_number=a.driver_number)):
        with pytest.raises(ProcessedLapError,match="conflict"):
            with Session(store) as db,db.begin():
                save_laps(db,[conflicting])
    with Session(store) as db:
        assert db.scalar(select(func.count()).select_from(ProcessedLapModel))==1
        assert db.scalar(select(func.count()).select_from(LapTraceModel))==0
        assert db.scalar(select(func.count()).select_from(LiveObservationModel))==0


def test_catalog_compare_and_production_gate(tmp_path,store,monkeypatch):
    root=fixture(tmp_path/"a")
    other=fixture(tmp_path/"b",key=200,year=2026)
    first=read(root,"AAA:1","BBB:2")
    second=read(other,"AAA:1")
    with Session(store) as db,db.begin():
        a,b=save_laps(db,first)
        c,=save_laps(db,second)
    def override():
        with Session(store) as db:
            yield db
    monkeypatch.setitem(app.dependency_overrides,get_db,override)
    monkeypatch.setattr(settings,"environment","test")
    monkeypatch.setattr(settings,"enable_private_weekend_history",False)
    url="/api/v1/processed-traces"
    with TestClient(app) as client:
        assert client.get(url+"/laps").status_code==404
        assert client.get(url+"/sessions").status_code==404
        assert client.get(url+"/compare",params={"primary_id":a["id"]}).status_code==404
        monkeypatch.setattr(settings,"enable_private_weekend_history",True)
        scopes=client.get(url+"/sessions",params={"limit":1})
        assert scopes.status_code==200 and scopes.headers["Cache-Control"]=="no-store"
        page_scopes=scopes.json()
        assert page_scopes["next_offset"]==1 and page_scopes["sessions"][0]["season"]==2026
        assert "samples" not in page_scopes["sessions"][0]
        a_scope=client.get(url+"/sessions",params={"season":2025}).json()["sessions"][0]
        assert a_scope["provider_session_key"]==100 and a_scope["lap_count"]==2 and a_scope["driver_count"]==2
        assert client.get(url+"/sessions",params={"offset":1}).json()["sessions"][0]==a_scope
        assert client.get(url+"/sessions",params={"season":2024}).json()["sessions"]==[]
        assert client.get(url+"/sessions",params={"limit":101}).status_code==422
        response=client.get(url+"/laps",params={"season":2025,"provider_session_key":100,"limit":1})
        assert response.status_code==200 and response.headers["Cache-Control"]=="no-store"
        page=response.json()
        assert page["next_offset"]==1 and page["laps"][0]["id"]==a["id"]
        assert "samples" not in page["laps"][0]
        assert client.get(url+"/laps",params={"season":2025,"offset":1}).json()["laps"][0]["id"]==b["id"]
        assert client.get(url+"/laps",params={"season":2024}).json()["laps"]==[]
        compare=client.get(url+"/compare",params={"primary_id":a["id"],"reference_id":b["id"]})
        assert compare.status_code==200 and compare.headers["Cache-Control"]=="no-store"
        body=compare.json()
        assert body["alignment"]=="source_relative_time_seconds" and body["raw_telemetry_available"] is False
        assert body["primary"]["samples"]["speed_kph"]==[120,130,None,140]
        for ref in (a["id"],c["id"]):
            assert client.get(url+"/compare",params={"primary_id":a["id"],"reference_id":ref}).status_code==422
        assert client.get(url+"/compare",params={"primary_id":9999}).status_code==404
        assert client.get("/processed.html").status_code==200
        assert "/processed.html" in client.get("/overview.html").text
        monkeypatch.setattr(settings,"environment","production")
        assert client.get(url+"/laps").status_code==404
        assert client.get(url+"/sessions").status_code==404


def test_cli_dry_run_no_database_and_no_secrets(tmp_path,capsys,monkeypatch):
    root=fixture(tmp_path)
    args=["--session",str(root),"--lap","AAA:1","--confirm-private-authorization"]
    monkeypatch.delenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE",raising=False)
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code==2
    monkeypatch.setenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE",ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"])
    assert main(args)==0
    out=capsys.readouterr().out
    report=json.loads(out)
    assert report["applied"] is False and report["laps"][0]["status"]=="validated"
    assert str(root) not in out and "samples" not in report["laps"][0]
    monkeypatch.setattr(settings,"environment","production")
    with pytest.raises(SystemExit):
        main(args+["--apply"])
