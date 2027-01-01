"""Original generated telemetry solely for offline self-tests; no provider access."""
from datetime import datetime, timedelta, timezone
from math import sin
from pathlib import Path

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import discover_session
from app.live.staging.archive_fetch import save_archive
from app.live.staging.config import REPLAY_SOURCE, StageConfig
from app.live.staging.corpus import CorpusSample

FIXTURE_ENV = {"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "fictional self-test only"}


def fictional_chunk(directory: Path, *, index, duration, offset, seconds):
    start = datetime(2025,1,1,tzinfo=timezone.utc)+timedelta(days=index)
    session_key, meeting_key = 700+index, 800+index
    manifest = discover_session(REPLAY_SOURCE,
        [dict(session_key=session_key, meeting_key=meeting_key, session_name="Fictional offline test",
              date_start=start.isoformat(), date_end=(start+timedelta(seconds=duration)).isoformat())],
        [dict(session_key=session_key, driver_number=n, full_name=f"Example {n}") for n in (11,22)],
        session_key=session_key)
    config = StageConfig(manifest, SourceMode.REPLAY, LiveAccessPolicy(provider_approved=True,
        persistence_approved=True, approval_reference="fictional offline test"))
    data = {"car":[], "location":[]}
    for tick in range(offset,offset+seconds):
        for i, driver in enumerate((11,22)):
            row = dict(session_key=session_key, meeting_key=meeting_key, driver_number=driver,
                       date=(start+timedelta(seconds=tick)).isoformat())
            data["car"].append(dict(row, speed=round(200+5*index+10*i+20*sin(tick/10)),
                                    throttle=80, brake=0, n_gear=5, rpm=9000))
            data["location"].append(dict(row, x=tick*10, y=i*30+tick))
    save_archive(config,data,directory)
    return CorpusSample(900+index,directory)
