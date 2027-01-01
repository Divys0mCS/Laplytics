"""Normalize documented provider objects without synthesizing timing semantics."""
from dataclasses import dataclass, field
from datetime import datetime,timedelta
from math import isfinite
import json

from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest,_date
from app.live.ingestion import RawEvent
from app.live.normalization import normalize_record
from app.live.staging.transport import Packet,TOPICS,MAX_PACKET_BYTES


@dataclass(frozen=True)
class LapReport:
    driver: int
    lap: int
    approximate_start: datetime | None
    received_at: datetime
    duration_ms: int | None
    sector_1_ms: int | None
    sector_2_ms: int | None
    sector_3_ms: int | None
    pit_out: bool | None


@dataclass(frozen=True)
class PositionReport:
    driver: int
    position: int
    observed_at: datetime
    received_at: datetime


def unique_fields(pairs):
    result={}
    for k,v in pairs:
        if k in result:
            raise ValueError("Duplicate JSON property")
        result[k]=v
    return result


def reject_constant(_):
    raise ValueError("Non-finite JSON value")


def positive_int(value,maximum=2**53-1):
    if type(value) is not int or not 1<=value<=maximum:
        raise ValueError("Invalid positive integer")
    return value


def milliseconds(value):
    if value is None:
        return None
    if type(value) not in (float,int) or not isfinite(value) or not .001<=value<=600:
        raise ValueError("Invalid reported duration")
    return round(value*1000)


def normalize_packet(packet: Packet,manifest: SessionManifest) -> LiveObservation | LapReport | PositionReport:
    if packet.topic not in TOPICS or not 0<len(packet.payload)<=MAX_PACKET_BYTES:
        raise ValueError("Unrecognized provider packet")
    if packet.received_at.utcoffset() is None:
        raise ValueError("Receipt timestamp must be aware")
    row=json.loads(packet.payload,object_pairs_hook=unique_fields,parse_constant=reject_constant)
    if not isinstance(row,dict):
        raise ValueError("Expected a provider JSON object")
    driver=positive_int(row["driver_number"])
    if (positive_int(row["session_key"])!=manifest.session.session_key
        or positive_int(row["meeting_key"])!=manifest.session.meeting_key or driver not in manifest.driver_numbers):
        raise ValueError("Report outside authorized session scope")
    def observed(field,optional=False):
        if optional and row.get(field) is None:
            return None
        value=_date(row[field])
        if not manifest.session.starts_at<=value<=manifest.session.ends_at or value>packet.received_at+timedelta(seconds=5):
            raise ValueError("Source timestamp outside declared window or future")
        return value
    if packet.topic=="v1/laps":
        pit=row.get("is_pit_out_lap")
        if pit is not None and type(pit) is not bool:
            raise ValueError("Unknown pit-out flag encoding")
        # OpenF1's lap start is approximate. No actual completion timestamp
        # or clean-lap classification is derived from it or its duration.
        return LapReport(driver,positive_int(row["lap_number"],1000),observed("date_start",True),
                         packet.received_at,milliseconds(row.get("lap_duration")),
                         *(milliseconds(row.get(f"duration_sector_{n}")) for n in (1,2,3)),pit)
    if packet.topic=="v1/position":
        return PositionReport(driver,positive_int(row["position"],100),observed("date"),packet.received_at)
    observed("date")
    return normalize_record(RawEvent(packet.topic,row),manifest,received_at=packet.received_at)


@dataclass(frozen=True)
class NormalizedFrame:
    """Private in-process envelope; a rejected source record has no value."""
    manifest: SessionManifest = field(repr=False)
    value: LiveObservation | LapReport | PositionReport | None = field(repr=False)

    def __post_init__(self):
        value=self.value
        if value is None:
            return
        if not isinstance(value,(LiveObservation,LapReport,PositionReport)):
            raise ValueError("Unknown normalized frame type")
        driver=value.driver_number if isinstance(value,LiveObservation) else value.driver
        if driver not in self.manifest.driver_numbers:
            raise ValueError("Normalized driver outside manifest")
        if isinstance(value,LiveObservation) and (
            value.source!=self.manifest.session.source or value.session_key!=self.manifest.session.session_key
        ):
            raise ValueError("Normalized identity outside manifest")
        observed=value.approximate_start if isinstance(value,LapReport) else value.observed_at
        if (value.received_at.utcoffset() is None or observed is not None and
            (observed.utcoffset() is None or not self.manifest.session.starts_at<=observed<=self.manifest.session.ends_at
             or observed>value.received_at+timedelta(seconds=5))):
            raise ValueError("Normalized timestamps outside manifest")


def normalized_frame(packet: Packet, manifest: SessionManifest) -> NormalizedFrame:
    try:
        return NormalizedFrame(manifest, normalize_packet(packet, manifest))
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, AttributeError):
        return NormalizedFrame(manifest, None)
