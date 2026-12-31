import pytest
from app.live.contracts import TimingChannels
from app.live.dashboard_fixture import dashboard_source, DURATION
from app.live.normalization import normalize_record


@pytest.mark.parametrize("changes", [
    {"lap_number": 0}, {"lap_number": 2}, {"last_lap_ms": 12000},
    {"gap_to_leader_ms": -1}, {"position": 0},
])
def test_invalid_timing_report(changes):
    with pytest.raises(ValueError):
        TimingChannels(**({"lap_number":1,"completed_laps":0}|changes))


def test_explicit_fixture_timings_and_sectors():
    source=dashboard_source(speed=0)
    timing=[normalize_record(raw,source.manifest) for raw in source.records if raw.topic=="timing"]
    assert len(timing)==(DURATION+1)*4
    first=timing[0].channels
    assert first.last_lap_ms is None and first.position is None
    last=[o.channels for o in timing[-4:]]
    assert [c.position for c in last]==[1,2,3,4]
    assert last[0].last_lap_ms==18000
    assert sum([last[0].sector_1_ms,last[0].sector_2_ms,last[0].sector_3_ms])==last[0].last_lap_ms
    assert last[0].gap_to_leader_ms==0
    assert last[-1].gap_to_leader_ms is None  # different lap count
