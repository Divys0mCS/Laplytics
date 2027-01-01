"""Apply a fully prepared private batch inside the caller's one transaction."""
from collections import defaultdict

from app.historical.batch_import import verify_fingerprint
from app.historical.weekend_store import save_sessions
from app.historical.processed_lap_store import save_laps


def apply_batch(db, batch, *, expected_fingerprint):
    verify_fingerprint(batch,expected_fingerprint)
    weekends=save_sessions(db,list(batch.weekends))
    groups=defaultdict(list)
    for lap in batch.processed:
        groups[lap.provider_session_key].append(lap)
    traces=[]
    for key in sorted(groups):
        traces.extend(save_laps(db,groups[key]))
    return {"weekend":weekends,"processed":traces}
