"""Bind a private aggregate provider report to the declared manifest and run."""
from app.ops.release_evidence import digest, utc


def manifest_digest(manifest):
    session = manifest.session.model_dump(mode="json")
    for field in ("starts_at", "ends_at"):
        session[field] = utc(getattr(manifest.session, field))
    drivers = sorted((d.model_dump(mode="json") for d in manifest.drivers),
                     key=lambda item: item["driver_number"])
    return digest({"schema": "laplytics-session-scope-v1", "session": session, "drivers": drivers})


def run_context(manifest, started, ended):
    if not manifest.session.starts_at <= started <= ended:
        raise ValueError("Invalid provider run chronology")
    return {"manifest_sha256": manifest_digest(manifest), "started_at": utc(started),
            "ended_at": utc(ended), "declared_start": utc(manifest.session.starts_at),
            "declared_end": utc(manifest.session.ends_at)}
