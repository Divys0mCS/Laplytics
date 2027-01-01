"""Offline decoder for SignalR-shaped compressed car and position messages.

Accepts isolated message payloads, not a hub URL or network connection. Source
and session identities belong to a caller-supplied manifest; this code never
discovers provider sessions or manufactures missing measurements.
"""
from base64 import b64decode
from binascii import Error as Base64Error
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from math import isfinite
import re
import zlib

from app.live.discovery import SessionManifest, _date
from app.live.ingestion import RawEvent

MAX_COMPRESSED_BYTES = 256 * 1024
MAX_DECOMPRESSED_BYTES = 2 * 1024 * 1024
MAX_BASE64_CHARS = ((MAX_COMPRESSED_BYTES + 2) // 3) * 4
MAX_ENTRIES = 256
MAX_OBSERVATIONS = 2048
TOPICS = frozenset({"CarData.z", "Position.z"})
CAR_KEYS = {"0": "rpm", "2": "speed", "3": "n_gear", "4": "throttle",
            "5": "brake", "45": "drs"}
DRIVER_KEY = re.compile(r"[1-9][0-9]{0,8}")


class SignalRDecodeError(ValueError):
    """Malformed frame, unsupported encoding or observation outside scope."""


@dataclass(frozen=True)
class SignalREnvelope:
    topic: str
    compressed_payload: str
    received_at: datetime


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SignalRDecodeError("Duplicate JSON key")
        result[key] = value
    return result


def reject_constant(_):
    raise SignalRDecodeError("Non-finite JSON constant")


def _inflate(encoded: str) -> dict:
    if type(encoded) is not str or not 0 < len(encoded) <= MAX_BASE64_CHARS:
        raise SignalRDecodeError("Invalid compressed frame size")
    try:
        compressed = b64decode(encoded, validate=True)
    except (ValueError, Base64Error) as exc:
        raise SignalRDecodeError("Invalid Base64 frame") from exc
    if not 0 < len(compressed) <= MAX_COMPRESSED_BYTES:
        raise SignalRDecodeError("Invalid compressed frame size")
    # Accept only one complete raw-DEFLATE or zlib stream; no concatenation,
    # trailing bytes, truncated input, or unbounded inflation.
    decoded = None
    for wbits in (-zlib.MAX_WBITS, zlib.MAX_WBITS):
        decoder = zlib.decompressobj(wbits)
        try:
            data = decoder.decompress(compressed, MAX_DECOMPRESSED_BYTES + 1)
        except zlib.error:
            continue
        if len(data) > MAX_DECOMPRESSED_BYTES or decoder.unconsumed_tail:
            raise SignalRDecodeError("Decompressed frame exceeds limit")
        if not decoder.eof or decoder.unused_data:
            raise SignalRDecodeError("Incomplete or trailing compressed data")
        decoded = data
        break
    if decoded is None:
        raise SignalRDecodeError("Unsupported compressed data")
    try:
        document = json.loads(decoded.decode("utf-8"), object_pairs_hook=unique_fields,
                              parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise SignalRDecodeError("Invalid compressed JSON") from exc
    if not isinstance(document, dict):
        raise SignalRDecodeError("Frame must contain a JSON object")
    return document


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise SignalRDecodeError("Invalid numeric channel")
    return value


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise SignalRDecodeError("Invalid integer channel")
    return value


def _car(row):
    if not isinstance(row, dict) or not isinstance(row.get("Channels"), dict):
        raise SignalRDecodeError("Expected car channel object")
    raw = row["Channels"]
    result = {}
    for key, target in CAR_KEYS.items():
        value = raw.get(key)
        if value is None:
            continue
        if target == "brake":
            if type(value) not in (int, bool) or value not in (0, 1, 100):
                raise SignalRDecodeError("Unsupported brake state")
            result[target] = 100 if value else 0
        elif target == "n_gear":
            result[target] = _integer(value, 0, 8)
        elif target == "rpm":
            result[target] = _integer(value, 0, 30000)
        elif target == "drs":
            result[target] = _integer(value, 0, 255)
        elif target == "speed":
            result[target] = _number(value, 0, 600)
        else:
            result[target] = _number(value, 0, 100)
    if not result:
        raise SignalRDecodeError("Missing measured car channels")
    return result


def _position(row):
    if not isinstance(row, dict):
        raise SignalRDecodeError("Expected position object")
    result = {target: _number(row.get(key), -1e9, 1e9)
              for key, target in (("X", "x"), ("Y", "y"))}
    if row.get("Z") is not None:
        result["z"] = _number(row["Z"], -1e9, 1e9)
    return result


def decode_message(message: SignalREnvelope, manifest: SessionManifest) -> tuple[RawEvent, ...]:
    """Validate a whole message before emitting any observations.

    Source timestamps come from each inner reading, not the delivery envelope.
    Car and position records remain independent; no interpolation or timing
    reports are synthesized. No provider session/driver IDs are guessed.
    """
    if message.topic not in TOPICS:
        raise SignalRDecodeError("Unsupported message topic")
    received = message.received_at
    if not isinstance(received, datetime) or received.utcoffset() is None:
        raise SignalRDecodeError("Receipt timestamp must be timezone aware")
    document = _inflate(message.compressed_payload)
    is_car = message.topic == "CarData.z"
    entries = document.get("Entries" if is_car else "Position")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ENTRIES:
        raise SignalRDecodeError("Invalid message entries")
    identity = manifest.session
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise SignalRDecodeError("Invalid message entry")
        try:
            observed = _date(entry.get("Utc" if is_car else "Timestamp"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise SignalRDecodeError("Invalid source timestamp") from exc
        if not identity.starts_at <= observed <= identity.ends_at or observed > received + timedelta(seconds=5):
            raise SignalRDecodeError("Source timestamp outside manifest or ahead of receipt")
        drivers = entry.get("Cars" if is_car else "Entries")
        if not isinstance(drivers, dict) or not 1 <= len(drivers) <= 100:
            raise SignalRDecodeError("Invalid driver readings")
        for key, row in drivers.items():
            if not DRIVER_KEY.fullmatch(key) or int(key) not in manifest.driver_numbers:
                raise SignalRDecodeError("Driver outside declared session")
            if len(result) >= MAX_OBSERVATIONS:
                raise SignalRDecodeError("Observation count exceeds limit")
            channels = _car(row) if is_car else _position(row)
            result.append(RawEvent("car_data" if is_car else "location",
                {"session_key": identity.session_key, "meeting_key": identity.meeting_key,
                 "driver_number": int(key), "date": observed.isoformat(), **channels},
                received_at=received))
    return tuple(result)
