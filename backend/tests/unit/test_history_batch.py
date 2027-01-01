"""Mixed private batch preflight and atomicity; local fictional material."""
import json

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.database.base import Base
from app.database.models import HistoricalWeekendModel, ProcessedLapModel, LiveObservationModel, LapTraceModel
from app.historical import batch_import
from app.historical.batch_import import BatchImportError, prepare_batch
from app.historical.batch_store import apply_batch
from app.historical.processed_laps import ProcessedLapError, read_processed_laps
from app.historical.processed_lap_store import save_laps
from scripts.import_history_batch import main
from tests.fixtures.history_batch_files import mixed
from tests.fixtures.processed_lap_files import write, change, ENV


def prepare(root):
    return prepare_batch(root,"plan.json",confirm_private_authorization=True,env=ENV)


def test_mixed_scopes_fingerprint_order_and_metadata(tmp_path):
    plan=mixed(tmp_path)
    batch=prepare(tmp_path);summary=batch.summary()
    assert summary["weekend"]["sessions"]==2 and summary["weekend"]["lap_rows"]==2
    assert summary["processed"]=={"laps":2,"source_sessions":2,"seasons":[2025,2026],"source_samples":8}
    assert not summary["raw_telemetry_available"] and not summary["cross_source_identity_verified"]
    assert str(tmp_path) not in json.dumps(summary)
    assert ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"] not in json.dumps(summary)
    plan["weekend"].reverse();plan["processed"].reverse();write(tmp_path/"plan.json",plan)
    assert prepare(tmp_path).fingerprint==batch.fingerprint
    change(tmp_path/"json-a"/"AAA"/"1_tel.json",speed=[121,130,None,140])
    assert prepare(tmp_path).fingerprint!=batch.fingerprint


@pytest.mark.parametrize("value",["../escape","/absolute","C:/path","a\\b","missing"])
def test_escape_or_missing_directory_rejected(tmp_path,value):
    plan=mixed(tmp_path)
    plan["processed"][0]["directory"]=value;write(tmp_path/"plan.json",plan)
    with pytest.raises(BatchImportError):prepare(tmp_path)


def test_symlink_duplicate_incomplete_and_budget(tmp_path,monkeypatch):
    plan=mixed(tmp_path)
    (tmp_path/"linked").symlink_to(tmp_path/"csv-a",target_is_directory=True)
    plan["weekend"][0]["directory"]="linked";write(tmp_path/"plan.json",plan)
    with pytest.raises(BatchImportError,match="Symlink"):prepare(tmp_path)
    plan["weekend"][0]["directory"]="csv-a";plan["weekend"].append({"directory":"csv-a"})
    write(tmp_path/"plan.json",plan)
    with pytest.raises(BatchImportError,match="Duplicate"):prepare(tmp_path)
    plan["weekend"].pop();plan["processed"].append(plan["processed"][0]);write(tmp_path/"plan.json",plan)
    with pytest.raises(BatchImportError,match="Duplicate"):prepare(tmp_path)
    plan["processed"].pop();write(tmp_path/"plan.json",plan)
    monkeypatch.setattr(batch_import,"MAX_PROCESSED_SAMPLES",7)
    with pytest.raises(BatchImportError,match="budget"):prepare(tmp_path)
    (tmp_path/"csv-b"/"2026-Other GP-Qualifying-weather.csv").unlink()
    with pytest.raises(ValueError,match="Incomplete"):prepare(tmp_path)


@pytest.mark.parametrize("plan",[{"version":True},{"version":2},{"version":1,"weekend":[]},
    {"version":1,"unknown":[]},{"version":1,"weekend":[{"directory":".","season":True}]}])
def test_plan_schema(tmp_path,plan):
    write(tmp_path/"plan.json",plan)
    with pytest.raises(BatchImportError):prepare(tmp_path)


def test_authorization_and_cli_preview(tmp_path,monkeypatch,capsys):
    mixed(tmp_path)
    with pytest.raises(BatchImportError,match="authorized"):
        prepare_batch(tmp_path,"plan.json",confirm_private_authorization=False,env=ENV)
    args=["--root",str(tmp_path),"--plan","plan.json","--confirm-private-authorization"]
    monkeypatch.setenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE",ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"])
    assert main(args)==0
    out=capsys.readouterr().out
    result=json.loads(out)
    assert result["applied"] is False and result["outcomes"]["processed"][0]["status"]=="validated"
    assert "samples" not in result["outcomes"]["processed"][0] and str(tmp_path) not in out
    monkeypatch.setattr(settings,"environment","production")
    with pytest.raises(SystemExit):main(args+["--apply","--expected-fingerprint",result["fingerprint"]])
    with pytest.raises(SystemExit):main(args+["--apply"])


def test_cross_store_atomicity_and_fingerprint(tmp_path):
    mixed(tmp_path);batch=prepare(tmp_path)
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with pytest.raises(BatchImportError,match="fingerprint"):
        with Session(engine) as db,db.begin():apply_batch(db,batch,expected_fingerprint="a"*64)
    # Pre-existing conflict is found only after writing CSV scopes and the first
    # trace group; the one transaction must roll back all those insertions.
    other,=read_processed_laps(tmp_path/"json-b",["BBB:2"],confirm_private_authorization=True,env=ENV)
    with Session(engine) as db,db.begin():save_laps(db,[other])
    change(tmp_path/"json-b"/"BBB"/"2_tel.json",speed=[121,130,None,140])
    changed=prepare(tmp_path)
    with pytest.raises(ProcessedLapError,match="fingerprint"):
        with Session(engine) as db,db.begin():apply_batch(db,changed,expected_fingerprint=changed.fingerprint)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(HistoricalWeekendModel))==0
        assert db.scalar(select(func.count()).select_from(ProcessedLapModel))==1
    with Session(engine) as db,db.begin():
        first=apply_batch(db,batch,expected_fingerprint=batch.fingerprint)
        assert [s["status"] for s in first["weekend"]]==["inserted","inserted"]
        assert [s["status"] for s in first["processed"]]==["inserted","unchanged"]
        repeat=apply_batch(db,batch,expected_fingerprint=batch.fingerprint)
        assert all(x["status"]=="unchanged" for rows in repeat.values() for x in rows)
        assert db.scalar(select(func.count()).select_from(LapTraceModel))==0
        assert db.scalar(select(func.count()).select_from(LiveObservationModel))==0
    engine.dispose()
