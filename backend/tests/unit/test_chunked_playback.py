"""Offline chunked playback tests using generated fictional archives."""
import asyncio
from datetime import datetime,timedelta,timezone
import json

import pytest
from fastapi.testclient import TestClient

from app.live.staging import chunked_playback
from app.live.staging.archive import HistoricalReplayRejected
from app.live.staging.chunked_playback import ChunkedReplay,prepare_chunked_replay
from app.live.staging.lifecycle import run_stage
from app.live.staging.normalize import normalize_packet
from app.live.staging.state import StageState
from scripts.run_live_stage import main
from test_replay_corpus import make_sample,ENV


def chunks(root,*,offset=5):
    start=datetime(2025,1,1,tzinfo=timezone.utc)
    end=start+timedelta(seconds=20)
    a=make_sample(root,0,seconds=3,start=start,end=end,directory=root/"first")
    b=make_sample(root,0,seconds=3,start=start,end=end,offset=offset,directory=root/"second")
    return a.directory,b.directory


def prepare(paths):
    return prepare_chunked_replay(paths,confirm_private_authorization=True,env=ENV)


def test_preflight_scope_pacing_gap_and_source_time(tmp_path):
    paths=chunks(tmp_path)
    plan=prepare(paths)
    summary=plan.summary()
    assert summary["chunks"]==2 and summary["records"]==24
    assert summary["observed_span_seconds"]==7 and summary["largest_inter_chunk_gap_seconds"]==3
    assert summary["full_session_coverage_verified"] is False
    assert str(tmp_path) not in json.dumps(summary) and "fictional test" not in repr(plan)
    tick=[0.0];now=datetime(2027,1,1,tzinfo=timezone.utc)
    async def sleep(delay):tick[0]+=delay
    async def collect():
        return [normalize_packet(p,plan.config.manifest) async for p in ChunkedReplay(plan,speed=2).packets(
            clock=lambda:tick[0],sleep=sleep,utcnow=lambda:now+timedelta(seconds=tick[0]))]
    result=asyncio.run(collect())
    assert len(result)==24 and tick[0]==3.5
    assert all(r.observed_at.year==2025 and r.received_at.year==2027 for r in result)
    assert sorted({(r.received_at-now).total_seconds() for r in result})==[0,.5,1,2.5,3,3.5]


def test_overlap_wrong_manifest_duplicates_approval_and_budget(tmp_path,monkeypatch):
    a,b=chunks(tmp_path,offset=2)
    with pytest.raises(ValueError,match="overlap"):prepare([a,b])
    with pytest.raises(ValueError,match="chronological"):prepare([b,a])
    with pytest.raises(ValueError,match="Duplicate"):prepare([a,a])
    wrong=make_sample(tmp_path,1,seconds=3)
    with pytest.raises(ValueError,match="manifest"):prepare([a,wrong.directory])
    with pytest.raises(ValueError,match="authorized"):
        prepare_chunked_replay([a],confirm_private_authorization=False,env=ENV)
    with pytest.raises(ValueError,match="authorized"):
        prepare_chunked_replay([a],confirm_private_authorization=True,env={})
    monkeypatch.setattr(chunked_playback,"MAX_RECORDS",11)
    with pytest.raises(ValueError,match="budget"):prepare([a])


def test_missing_symlink_or_corrupted_chunk_preflight(tmp_path):
    a,b=chunks(tmp_path)
    (b/"car.json").unlink()
    with pytest.raises(ValueError,match="missing"):prepare([a,b])
    (b/"car.json").symlink_to(a/"car.json")
    with pytest.raises(ValueError,match="links"):prepare([a,b])


def test_modified_later_chunk_fails_closed_and_keeps_previous_accounting(tmp_path):
    a,b=chunks(tmp_path)
    plan=prepare([a,b])
    rows=json.loads((b/"car.json").read_text());rows[0]["speed"]+=1
    (b/"car.json").write_text(json.dumps(rows))
    source=ChunkedReplay(plan,speed=10)
    state=StageState(plan.config)
    # Use a virtual pacing clock but the existing processing lifecycle.
    tick=[0.0]
    async def sleep(delay):tick[0]+=delay
    async def execute():
        await run_stage(plan.config,lambda:source.packets(clock=lambda:tick[0],sleep=sleep),
            state.consume,state.clear_current,state.report,max_seconds=5)
    asyncio.run(execute())
    assert state.report.status=="failed" and state.report.stop_reason=="archive_integrity_failed"
    assert state.report.received==state.accepted==12 and state.report.invalid==0
    assert state.report.retries==0
    assert not state.diagnostics()["operational"]["ready_for_private_viewing"]


def test_first_chunk_mutation_emits_nothing(tmp_path):
    a,b=chunks(tmp_path)
    plan=prepare([a,b]);(a/"car.json").write_text("[]")
    seen=[]
    async def collect():
        async for row in ChunkedReplay(plan).packets():seen.append(row)
    with pytest.raises(HistoricalReplayRejected):
        asyncio.run(collect())
    assert seen==[]


def test_cli_preflight_and_private_websocket(tmp_path,monkeypatch,capsys):
    a,b=chunks(tmp_path)
    monkeypatch.setenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE",ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"])
    launched=[]
    monkeypatch.setattr("scripts.run_live_stage.uvicorn.run",lambda app,**kw:launched.append((app,kw)))
    args=["--mode","replay","--chunk",str(a),"--chunk",str(b),"--replay-speed","10",
          "--confirm-private-authorization"]
    assert main(args+["--preflight-only"])==0
    report=json.loads(capsys.readouterr().out)
    assert report["records"]==24 and not launched
    with pytest.raises(SystemExit):main(args+["--manifest",str(a/"manifest.json")])
    with pytest.raises(SystemExit):main(["--mode","fixture","--chunk",str(a)])
    main(args)
    app,kw=launched[0]
    assert kw["host"]=="127.0.0.1" and kw["proxy_headers"] is False
    base="http://127.0.0.1:8765"
    with TestClient(app,base_url=base,client=("127.0.0.1",40000)) as client:
        assert client.get("/api/stage/manifest").json()["mode"]=="replay"
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",
                                      headers={"origin":base}) as ws:
            for _ in range(20):
                frame=ws.receive_json()
                if frame["status"]=="completed":break
            assert frame["status"]=="completed" and frame["mode"]=="replay"
            assert frame["diagnostics"]["received"]==24
            assert frame["diagnostics"]["accepted"]==24
            assert frame["diagnostics"]["invalid"]==0
            assert len(frame["trace"])==6
        assert client.get("/api/stage/ready").status_code==503
