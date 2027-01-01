"""Bounded private local archival data; never fetch, persist or invent observations."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path

from app.live.access import SourceMode

from app.live.staging.config import StageConfig
from app.live.staging.normalize import normalize_packet, reject_constant, unique_fields
from app.live.staging.transport import MAX_PACKET_BYTES, Packet

MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_ROWS = 150_000
MAX_ARCHIVE_SPAN_SECONDS = 1800


class HistoricalReplayRejected(ValueError):
    """A historical archive became unavailable or failed its integrity check."""


@dataclass(frozen=True)
class ArchivedPacket:
    observed_at: datetime
    topic: str
    payload: bytes = field(repr=False)


def load_archive(config: StageConfig, *, car_data: Path, location: Path,
                 position: Path | None = None, now: datetime | None = None) -> tuple[ArchivedPacket, ...]:
    """Validate every record before opening a dashboard. Preserve chronological source time."""
    if config.mode != SourceMode.REPLAY:
        raise ValueError("Archive requires private replay mode")
    now = now or datetime.now(timezone.utc)
    config.require(now=now)
    files = [("v1/car_data", car_data), ("v1/location", location)]
    if position is not None:
        files.append(("v1/position", position))
    if len({path.resolve() for _, path in files}) != len(files):
        raise ValueError("Distinct archives required")
    remaining = MAX_ARCHIVE_BYTES
    packets = []
    for topic, path in files:
        with path.open("rb") as file:
            raw = file.read(remaining + 1)
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Archive byte limit exceeded")
        try:
            rows = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_constant)
            if not isinstance(rows, list) or not rows or len(packets) + len(rows) > MAX_ARCHIVE_ROWS:
                raise ValueError("Archive row limit or empty source")
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Expected object records")
                payload = json.dumps(row, allow_nan=False, separators=(",", ":")).encode()
                if len(payload) > MAX_PACKET_BYTES:
                    raise ValueError("Archive packet limit exceeded")
                normalized = normalize_packet(Packet(topic, payload, now), config.manifest)
                packets.append(ArchivedPacket(normalized.observed_at, topic, payload))
            del rows, raw
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            # Do not let raw records or sensitive paths enter an error response.
            raise ValueError("Invalid or out-of-scope archive records") from None
    packets.sort(key=lambda p: p.observed_at)
    if (packets[-1].observed_at - packets[0].observed_at).total_seconds() > MAX_ARCHIVE_SPAN_SECONDS:
        raise ValueError("Select a historical excerpt no longer than 30 minutes")
    return tuple(packets)


class ArchivedReplay:
    """Single chronological playback; source time stays distinct from local delivery."""

    def __init__(self, packets: tuple[ArchivedPacket, ...], *, speed=1):
        if type(speed) is not int or speed not in (1, 2, 5, 10) or not packets:
            raise ValueError("Unsupported replay speed or missing archive")
        self._packets, self.speed = packets, speed

    async def packets(self, *, clock=None, sleep=None, utcnow=None):
        import asyncio
        from time import monotonic

        clock = monotonic if clock is None else clock
        sleep = asyncio.sleep if sleep is None else sleep
        utcnow = (lambda: datetime.now(timezone.utc)) if utcnow is None else utcnow
        started = clock()
        first = self._packets[0].observed_at
        for row in self._packets:
            deadline = started + (row.observed_at - first).total_seconds() / self.speed
            # Even equal-time packets yield control to the viewer and cancellation.
            await sleep(max(0, deadline - clock()))
            yield Packet(row.topic, row.payload, utcnow())
