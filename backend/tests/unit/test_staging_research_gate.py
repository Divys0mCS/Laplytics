from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.state import StageState
from app.live.staging.research_gate import research_status
from test_staging_config import stage_manifest
from test_staging_normalization import packet


def test_report_does_not_qualify_as_historical_training_lap():
    manifest=stage_manifest("fixture:test")
    state=StageState(StageConfig(manifest,SourceMode.FIXTURE))
    state.consume(packet("v1/laps",lap_number=1,lap_duration=90,is_pit_out_lap=False,
                         date_start=manifest.session.starts_at.isoformat()))
    result=research_status(state)
    assert result["with_reported_duration"]==1 and result["training_eligible"]==0
    assert result["enabled"] is False
