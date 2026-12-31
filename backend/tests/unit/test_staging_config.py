from datetime import datetime,timedelta,timezone

import pytest

from app.live.access import SourceMode
from app.live.discovery import discover_session
from app.live.staging.config import OPENF1_SOURCE, StageConfig, provider_config


def stage_manifest(source=OPENF1_SOURCE):
    start=datetime(2027,1,1,tzinfo=timezone.utc)
    return discover_session(source,[{"session_key":42,"meeting_key":7,"session_name":"Test session",
        "date_start":start.isoformat(),"date_end":(start+timedelta(hours=2)).isoformat()}],
        [{"session_key":42,"driver_number":11,"full_name":"Test driver"}],session_key=42)


def test_provider_requires_authorization_token_exact_active_scope(tmp_path):
    manifest=stage_manifest()
    path=tmp_path/"manifest.json"
    path.write_text(manifest.model_dump_json())
    env={"LAPLYTICS_LIVE_APPROVAL_REFERENCE":"test-only attestation","OPENF1_ACCESS_TOKEN":"not-a-real-token"}
    now=manifest.session.starts_at
    config=provider_config(path,confirm_private_authorization=True,env=env,now=now)
    assert config.mode==SourceMode.PROVIDER and "not-a-real-token" not in repr(config)
    with pytest.raises(ValueError):
        provider_config(path,confirm_private_authorization=False,env=env,now=now)
    with pytest.raises(ValueError):
        provider_config(path,confirm_private_authorization=True,env={},now=now)
    with pytest.raises(ValueError):
        config.require(now=manifest.session.ends_at+timedelta(seconds=1))


def test_fixture_config_does_not_allow_provider_token():
    manifest=stage_manifest("fixture:local")
    StageConfig(manifest,SourceMode.FIXTURE).require()
    with pytest.raises(ValueError):
        StageConfig(manifest,SourceMode.FIXTURE,token="secret").require()
