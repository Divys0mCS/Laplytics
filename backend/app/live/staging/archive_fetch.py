"""Opt-in, bounded historical-only OpenF1 archive collection for private research."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
from time import monotonic, sleep

from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import SessionManifest, discover_session, _date
from app.live.staging.archive import load_archive
from app.live.staging.config import StageConfig, REPLAY_SOURCE
from app.live.staging.normalize import unique_fields, reject_constant, positive_int

BASE = "https://api.openf1.org/v1"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_RESPONSE_ROWS = 10_000
MAX_REQUESTS = 14
MIN_INTERVAL = 2.1  # Below published free-tier 30/minute and 3/second in one collector.
MAX_SECONDS = 120
REPO = Path(__file__).resolve().parents[4]
PRIVATE = REPO / "backend" / "data" / "private"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HistoricalClient:
    """One caller, no automatic retries, redirects, credentials or alternate host."""

    def __init__(self, opener=None, *, clock=monotonic, wait=sleep):
        self.opener = build_opener(NoRedirect()) if opener is None else opener
        self.clock, self.wait = clock, wait
        self.last = None
        self.requests = 0

    def rows(self, endpoint, params):
        if endpoint not in {"sessions", "drivers", "car_data", "location", "position"}:
            raise ValueError("Unknown historical endpoint")
        if self.requests >= MAX_REQUESTS:
            raise ValueError("Historical request budget exhausted")
        if self.last is not None:
            self.wait(max(0, MIN_INTERVAL - (self.clock() - self.last)))
        self.last = self.clock()
        self.requests += 1
        request = Request(f"{BASE}/{endpoint}?{urlencode(params)}", headers={"Accept": "application/json"})
        with self.opener.open(request, timeout=15) as response:
            if response.status != 200:
                raise ValueError("Historical response rejected")
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("Historical response too large")
        rows = json.loads(body, object_pairs_hook=unique_fields, parse_constant=reject_constant)
        if not isinstance(rows, list) or len(rows) > MAX_RESPONSE_ROWS or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Invalid historical response")
        return rows


def collect(client, *, session_key, drivers, start, seconds, policy, include_position=False, now=None):
    """Fetch only a named completed window, validate all rows before writing."""
    policy.require(SourceMode.REPLAY, persist=True)
    now = now or datetime.now(timezone.utc)
    key = positive_int(session_key)
    if (type(seconds) is not int or not 1 <= seconds <= MAX_SECONDS or
        not 1 <= len(drivers) <= 4 or len(set(drivers)) != len(drivers) or
        any(type(d) is not int or not 1 <= d <= 100 for d in drivers) or
        start.utcoffset() is None or now.utcoffset() is None or start >= now):
        raise ValueError("Explicit historical window and one to four drivers required")
    end = start + timedelta(seconds=seconds)
    sessions = client.rows("sessions", {"session_key": key})
    # Check completed window before driver or telemetry requests, using only
    # the returned matching session metadata (a positive numeric key).
    if len(sessions) != 1 or positive_int(sessions[0]["session_key"]) != key:
        raise ValueError("Expected exactly one explicit historical session")
    session = sessions[0]
    from app.live.staging.config import REPLAY_GRACE
    if (session.get("is_cancelled") is True or _date(session["date_end"]) + REPLAY_GRACE > now
        or not _date(session["date_start"]) <= start < end <= _date(session["date_end"])):
        raise ValueError("Selected window must belong to a completed noncancelled session")
    meeting_key = positive_int(session["meeting_key"])
    metadata = client.rows("drivers", {"session_key": key})
    if any(positive_int(row["session_key"]) != key or
           positive_int(row["meeting_key"]) != meeting_key for row in metadata):
        raise ValueError("Driver metadata is outside session scope")
    manifest = discover_session(REPLAY_SOURCE, sessions, metadata, session_key=key)
    if not set(drivers) <= manifest.driver_numbers:
        raise ValueError("Unknown selected driver")
    manifest = SessionManifest(session=manifest.session, drivers=[d for d in manifest.drivers if d.driver_number in drivers])
    config = StageConfig(manifest, SourceMode.REPLAY, policy)
    config.require(now=now)
    data = {"car": [], "location": []}
    if include_position:
        data["position"] = []
    for driver in drivers:
        parameters = {"session_key": key, "driver_number": driver,
                      "date>": start.isoformat(), "date<": end.isoformat()}
        for name in data:
            rows = client.rows("car_data" if name == "car" else name, parameters)
            if name != "position" and not rows:
                raise ValueError("No historical observations for selected driver/window")
            for row in rows:
                if (positive_int(row["driver_number"]) != driver or
                    not start < _date(row["date"]) < end):
                    raise ValueError("Historical response outside requested window or driver")
            data[name].extend(rows)
    if not data.get("position"):
        data.pop("position", None)
    return config, data


def private_path(output: Path):
    path = output.resolve()
    if path.is_relative_to(REPO) and (not path.is_relative_to(PRIVATE) or path == PRIVATE):
        raise ValueError("Use a new ignored private archive directory")
    if path.exists():
        raise ValueError("Archive directory already exists")
    return path


def _write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(data)


def save_archive(config, data, output, *, now=None):
    """Validate the exact serialized archive in a disposable directory, then publish privately."""
    config.policy.require(SourceMode.REPLAY, persist=True)
    output = private_path(output)
    if not {"car", "location"} <= set(data) <= {"car", "location", "position"}:
        raise ValueError("Invalid historical archive files")
    encoded = {f"{name}.json": json.dumps(rows, allow_nan=False, separators=(",", ":")).encode()
               for name, rows in data.items()}
    with tempfile.TemporaryDirectory(prefix="laplytics-history-") as folder:
        directory = Path(folder)
        for name, body in encoded.items():
            _write(directory / name, body)
        packets = load_archive(config, car_data=directory/"car.json", location=directory/"location.json",
                               position=directory/"position.json" if "position" in data else None, now=now)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(mode=0o700)  # Exclusive; never overwrite another archive.
    try:
        for name, body in encoded.items():
            _write(output / name, body)
        # Manifest is the final marker; interrupted writes are incomplete, not usable.
        _write(output / "manifest.json", config.manifest.model_dump_json(indent=2).encode())
    except BaseException:
        shutil.rmtree(output)
        raise
    return len(packets)
