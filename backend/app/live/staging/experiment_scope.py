"""Phase 16: explicit, disjoint full-window archive scopes for offline experiments."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from app.live.staging.archive_quality import inspect_archive
from app.live.staging.corpus import CorpusSample, archive_digest, load_sample
from app.live.staging.normalize import positive_int, reject_constant, unique_fields
from app.live.staging.session_replay import MAX_CHUNKS, MAX_RECORDS, MAX_SESSION_SECONDS

ROLES = ("train", "development", "test")
# The Phase 15 holdouts have already been examined; never call them untouched.
PREVIOUSLY_REVIEWED_CIRCUITS = frozenset({2, 39, 61})
MAX_PLAN_BYTES = 64 * 1024
MAX_SESSIONS = 12
MAX_EXPERIMENT_RECORDS = 2_400_000


@dataclass(frozen=True)
class SessionScope:
    role: str
    circuit_key: int
    chunks: tuple[Path, ...]


def validate_plan(scopes):
    scopes = tuple(scopes)
    if not 6 <= len(scopes) <= MAX_SESSIONS:
        raise ValueError("Six to twelve sessions required")
    paths, assignments = set(), {}
    roles = {role: set() for role in ROLES}
    for scope in scopes:
        if scope.role not in ROLES or not 1 <= len(scope.chunks) <= MAX_CHUNKS:
            raise ValueError("Invalid role or chunk count")
        circuit = positive_int(scope.circuit_key)
        if scope.role == "test" and circuit in PREVIOUSLY_REVIEWED_CIRCUITS:
            raise ValueError("Previously reviewed circuit cannot be an untouched test circuit")
        if assignments.setdefault(circuit, scope.role) != scope.role:
            raise ValueError("Circuit assigned to multiple roles")
        roles[scope.role].add(circuit)
        for chunk in scope.chunks:
            resolved = chunk.resolve()
            if resolved in paths:
                raise ValueError("Archive directory reused across experiment")
            paths.add(resolved)
    if any(len(circuits) < 2 for circuits in roles.values()):
        raise ValueError("At least two distinct circuits per role required")
    return scopes


def read_plan(path: Path, *, authority):
    """A local plan; no archive is opened before explicit research authorization."""
    authority.require()
    with path.open("rb") as file:
        data = file.read(MAX_PLAN_BYTES + 1)
    if len(data) > MAX_PLAN_BYTES:
        raise ValueError("Experiment plan too large")
    payload = json.loads(data, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if not isinstance(payload, dict) or set(payload) != {"sessions"} or not isinstance(payload["sessions"], list):
        raise ValueError("Expected explicit sessions plan")
    root = path.resolve().parent
    scopes = []
    for row in payload["sessions"]:
        if (not isinstance(row, dict) or set(row) != {"role", "circuit_key", "chunks"}
                or not isinstance(row["chunks"], list)):
            raise ValueError("Invalid session plan entry")
        chunks = []
        for entry in row["chunks"]:
            if not isinstance(entry, str) or not entry or Path(entry).is_absolute():
                raise ValueError("Use relative archive paths inside the private plan directory")
            chunk = (root / entry).resolve()
            if not chunk.is_relative_to(root) or chunk == root:
                raise ValueError("Archive path escapes plan directory")
            chunks.append(chunk)
        scopes.append(SessionScope(row["role"], row["circuit_key"], tuple(chunks)))
    return validate_plan(scopes)


def scan_full_sessions(scopes, *, authority, confirm_private_authorization, env=None, on_chunk=None):
    """Integrity gate, one chunk at a time. Callbacks may build in-memory features only.

    No training or publishing occurs until the entire corpus has passed.
    Full-window refers to selected drivers, not all entrants or original receipt time.
    """
    authority.require()
    scopes = validate_plan(scopes)
    meetings, sessions, fingerprints = set(), set(), set()
    total = 0
    results = []
    for scope in scopes:
        manifest = None
        last = None
        previous_end = {}
        session_hash = sha256()
        count = 0
        for path in scope.chunks:
            config, packets = load_sample(CorpusSample(scope.circuit_key, path),
                confirm_private_authorization=confirm_private_authorization, env=env)
            current = config.manifest
            if manifest is None:
                manifest = current
                identity = manifest.session
                if (identity.session_key in sessions or identity.meeting_key in meetings
                        or (identity.ends_at-identity.starts_at).total_seconds() > MAX_SESSION_SECONDS):
                    raise ValueError("Repeated meeting/session or out-of-scope duration")
                sessions.add(identity.session_key)
                meetings.add(identity.meeting_key)
            elif current != manifest:
                raise ValueError("Session chunk manifest mismatch")
            first, end = packets[0].observed_at, packets[-1].observed_at
            if last is not None and first <= last:
                raise ValueError("Session chunks overlap or are unordered")
            last = end
            count += len(packets)
            total += len(packets)
            if count > MAX_RECORDS or total > MAX_EXPERIMENT_RECORDS:
                raise ValueError("Experiment record budget exceeded")
            quality = inspect_archive(config, packets)
            digest = archive_digest(config, packets)
            if (quality["assessment"] != "coverage_passed" or quality["duplicates"]
                    or quality["conflicts"] or digest in fingerprints):
                raise ValueError("Chunk quality or uniqueness check failed")
            fingerprints.add(digest)
            session_hash.update(bytes.fromhex(digest))
            from datetime import timedelta
            for driver in quality["drivers"]:
                for channel in ("car_data", "location"):
                    details = driver[channel]
                    key = (driver["driver_number"], channel)
                    start_channel = first + timedelta(seconds=details["leading_gap_s"])
                    end_channel = end - timedelta(seconds=details["trailing_gap_s"])
                    if key in previous_end:
                        if not 0 < (start_channel-previous_end[key]).total_seconds() <= 2:
                            raise ValueError("Cross-chunk channel coverage gap")
                    elif (start_channel-identity.starts_at).total_seconds() > 5:
                        raise ValueError("Session leading coverage gap")
                    previous_end[key] = end_channel
            if on_chunk is not None:
                on_chunk(scope, config, packets)
            del packets
        if any((identity.ends_at-end).total_seconds() > 5 for end in previous_end.values()):
            raise ValueError("Session trailing coverage gap")
        results.append({"role": scope.role, "circuit_key": scope.circuit_key,
                        "meeting_key": identity.meeting_key, "session_key": identity.session_key,
                        "records": count, "chunks": len(scope.chunks), "fingerprint": session_hash.hexdigest()})
    serial = json.dumps(sorted(results, key=lambda r: r["session_key"]), sort_keys=True, separators=(",", ":"))
    return {"classification": "fictional_experiment_scope" if authority.fictional_self_test else "private_authorized_experiment_scope",
            "assessment": "selected_manifest_full_windows_passed", "observations": total, "sessions": results,
            "fingerprint": sha256(("phase16-v1:"+serial).encode()).hexdigest(),
            "circuit_identity_independently_verified": False, "all_entrants_verified": False,
            "original_receipts_verified": False, "production_live_enabled": False, "real_ml_enabled": False}
