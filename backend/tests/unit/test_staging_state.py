from datetime import timedelta

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.state import StageState
from test_staging_config import stage_manifest
from test_staging_normalization import packet


def test_bounded_trace_duplicate_conflict_and_stale_channels():
    manifest=stage_manifest("fixture:test")
    state=StageState(StageConfig(manifest,SourceMode.FIXTURE),trace_limit=2)
    for i in range(3):
        p=packet("v1/car_data",date=(manifest.session.starts_at+timedelta(seconds=i)).isoformat(),speed=200+i)
        state.consume(p)
    state.consume(p)
    state.consume(packet("v1/car_data",date=(manifest.session.starts_at+timedelta(seconds=2)).isoformat(),speed=999))
    result=state.snapshot(11,now=p.received_at)
    assert len(result["trace"])==2 and result["analytics"]["mean_speed"]==201.5
    assert result["diagnostics"]["duplicates"]==1 and result["diagnostics"]["conflicts"]==1
    assert state.snapshot(11,now=p.received_at+timedelta(seconds=6))["drivers"][0]["car"] is None
    state.clear_current()
    assert not state.snapshot(11,now=p.received_at)["trace"]


def test_lap_reports_fill_missing_without_inventing_or_overwriting():
    manifest=stage_manifest("fixture:test")
    state=StageState(StageConfig(manifest,SourceMode.FIXTURE),lap_limit=2)
    p=packet("v1/laps",lap_number=1,lap_duration=None,duration_sector_1=30)
    state.consume(p)
    assert state.snapshot(11,now=p.received_at)["drivers"][0]["last_reported_lap"] is None
    state.consume(packet("v1/laps",lap_number=1,lap_duration=90,duration_sector_2=29))
    state.consume(packet("v1/laps",lap_number=1,lap_duration=91))
    lap=state.snapshot(11,now=p.received_at)["drivers"][0]["last_reported_lap"]
    assert lap["duration_ms"]==90000 and lap["sector_1_ms"]==30000 and lap["sector_3_ms"] is None
    assert state.conflicts==1
