"""Bounded multi-session archive scope and descriptive review; no ML or network."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from app.live.staging.archive import load_archive
from app.live.staging.archive_quality import inspect_archive
from app.live.staging.config import replay_config
from app.live.staging.normalize import positive_int

MAX_SAMPLES = 8
MIN_CIRCUITS = 3


@dataclass(frozen=True)
class CorpusSample:
    circuit_key: int  # Operator checks against authorized session metadata.
    directory: Path

    def __post_init__(self):
        positive_int(self.circuit_key)


def validate_samples(samples):
    samples = tuple(samples)
    if not MIN_CIRCUITS <= len(samples) <= MAX_SAMPLES:
        raise ValueError("Choose three to eight explicit archived sessions")
    if len({s.directory.resolve() for s in samples}) != len(samples):
        raise ValueError("Duplicate archive directory")
    return samples


def load_sample(sample, *, confirm_private_authorization, env=None):
    config = replay_config(sample.directory/"manifest.json", confirm_private_authorization=confirm_private_authorization, env=env)
    position = sample.directory/"position.json"
    return config, load_archive(config, car_data=sample.directory/"car.json", location=sample.directory/"location.json",
                                position=position if position.exists() else None)


def archive_digest(config, packets):
    """Integrity fingerprint, not independent proof of provider provenance."""
    digest = sha256()
    digest.update(config.manifest.model_dump_json().encode())
    for packet in packets:
        for part in (packet.topic.encode(), packet.observed_at.isoformat().encode(), packet.payload):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    return digest.hexdigest()


def review_corpus(samples, *, confirm_private_authorization, env=None):
    samples = validate_samples(samples)
    results = []
    sessions, meetings, circuits, fingerprints = set(), set(), set(), set()
    for sample in samples:
        config, packets = load_sample(sample, confirm_private_authorization=confirm_private_authorization, env=env)
        identity = config.manifest.session
        digest = archive_digest(config, packets)
        if identity.session_key in sessions or identity.meeting_key in meetings or digest in fingerprints:
            raise ValueError("Distinct session and meeting scope required")
        sessions.add(identity.session_key)
        meetings.add(identity.meeting_key)
        circuits.add(sample.circuit_key)
        fingerprints.add(digest)
        report = inspect_archive(config, packets)
        results.append({"session_key": identity.session_key, "meeting_key": identity.meeting_key,
                        "circuit_key": sample.circuit_key, "fingerprint": digest,
                        "records": report["raw_records"], "unique_records": report["unique_records"],
                        "observed_span_s": report["observed_span_s"], "drivers": report["expected_drivers"],
                        "assessment": report["assessment"], "duplicates": report["duplicates"],
                        "conflicts": report["conflicts"]})
        del packets
    passed = len(circuits) >= MIN_CIRCUITS and all(r["assessment"] == "coverage_passed" for r in results)
    return {"classification": "private_multicircuit_archive_review", "assessment": "coverage_passed" if passed else "coverage_limited",
            "sessions": len(sessions), "meetings": len(meetings), "declared_circuits": len(circuits),
            "observations": sum(r["records"] for r in results), "samples": results,
            "circuit_identity_independently_verified": False, "source_accuracy_verified": False,
            "full_session_coverage_verified": False, "real_ml_enabled": False, "production_live_enabled": False}
