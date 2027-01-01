"""Bounded, explicit, offline multi-source historical import plan."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re

from app.historical.processed_laps import parse_selection, read_processed_laps
from app.historical.weekend_discovery import aggregate, discover
from app.live.staging.tracinginsights_review import _private_root, _unique, _reject_constant

MAX_PLAN_BYTES = 64 * 1024
MAX_ENTRIES = 8
MAX_WEEKENDS = 48
MAX_CSV_BYTES = 64 * 1024 * 1024
MAX_LAP_ROWS = 120_000
MAX_WEATHER_ROWS = 24_000
MAX_PROCESSED_LAPS = 48
MAX_PROCESSED_SAMPLES = 200_000


class BatchImportError(ValueError):
    """Invalid local plan or complete batch rejection."""


def _child(root, value, *, directory):
    if (not isinstance(value,str) or not value or len(value)>512
            or "\\" in value or any(ord(c)<32 for c in value)):
        raise BatchImportError("Invalid relative plan path")
    relative=PurePosixPath(value)
    if relative.is_absolute() or ".." in relative.parts or any(":" in p for p in relative.parts):
        raise BatchImportError("Plan paths must stay under the selected private root")
    path=root
    for part in relative.parts:
        path=path/part
        if path.is_symlink():
            raise BatchImportError("Symlink plan paths are not supported")
    if not path.resolve().is_relative_to(root) or not (path.is_dir() if directory else path.is_file()):
        raise BatchImportError("Missing or invalid local plan input")
    return path


def _plan(root, plan_name):
    path=_child(root,plan_name,directory=False)
    with path.open("rb") as handle:
        raw=handle.read(MAX_PLAN_BYTES+1)
    if len(raw)>MAX_PLAN_BYTES:
        raise BatchImportError("Plan byte limit exceeded")
    plan=json.loads(raw,object_pairs_hook=_unique,parse_constant=_reject_constant)
    if (not isinstance(plan,dict) or set(plan)-{"version","weekend","processed"}
            or type(plan.get("version")) is not int or plan["version"]!=1):
        raise BatchImportError("Unsupported import plan")
    weekends=plan.get("weekend",[])
    processed=plan.get("processed",[])
    if (not isinstance(weekends,list) or not isinstance(processed,list)
            or not 1<=len(weekends)+len(processed)<=MAX_ENTRIES):
        raise BatchImportError("Choose one to eight explicit local directories")
    weekend_specs,processed_specs=[],[]
    for entry in weekends:
        if not isinstance(entry,dict) or set(entry)-{"directory","season","event"} or "directory" not in entry:
            raise BatchImportError("Invalid weekend plan entry")
        season,event=entry.get("season"),entry.get("event")
        if season is not None and (type(season) is not int or not 1950<=season<=2100):
            raise BatchImportError("Invalid plan season filter")
        if event is not None and (not isinstance(event,str) or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .()'-]{0,99}",event)):
            raise BatchImportError("Invalid plan event filter")
        weekend_specs.append((_child(root,entry["directory"],directory=True),season,event))
    count=0
    for entry in processed:
        if not isinstance(entry,dict) or set(entry)!={"directory","laps"} or not isinstance(entry["laps"],list):
            raise BatchImportError("Invalid processed trace plan entry")
        parse_selection(entry["laps"])
        count+=len(entry["laps"])
        processed_specs.append((_child(root,entry["directory"],directory=True),entry["laps"]))
    if count>MAX_PROCESSED_LAPS:
        raise BatchImportError("Processed lap selection budget exceeded")
    return weekend_specs,processed_specs


def _fingerprint(weekends,processed):
    identities=[("weekend",item.season,item.event,item.session,item.lap_sha256,item.weather_sha256)
                for item in weekends]
    identities.extend(("processed",item.provider_session_key,item.driver_code,item.lap_number,item.fingerprint)
                      for item in processed)
    return sha256(json.dumps([1,sorted(identities)],separators=(",",":"),ensure_ascii=True).encode()).hexdigest()


@dataclass(frozen=True)
class PreparedBatch:
    weekends: tuple
    processed: tuple
    fingerprint: str
    excluded_empty_telemetry_files: int
    excluded_unsupported_telemetry_files: int

    def summary(self):
        return {
            "classification":"private_historical_batch_plan",
            "fingerprint":self.fingerprint,
            "weekend":aggregate(self.weekends),
            "processed":{
                "laps":len(self.processed),
                "source_sessions":len({item.provider_session_key for item in self.processed}),
                "seasons":sorted({item.season for item in self.processed}),
                "source_samples":sum(item.summary["sample_count"] for item in self.processed),
            },
            "excluded_empty_telemetry_files":self.excluded_empty_telemetry_files,
            "excluded_unsupported_telemetry_files":self.excluded_unsupported_telemetry_files,
            "raw_telemetry_available":False,"calendar_coverage_verified":False,
            "cross_source_identity_verified":False,
        }


def prepare_batch(root, plan_name, *, confirm_private_authorization, env=None):
    env=os.environ if env is None else env
    if (confirm_private_authorization is not True or
            not env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE","").strip()):
        raise BatchImportError("Explicit authorized private historical import required")
    root=_private_root(Path(root))
    weekend_specs,processed_specs=_plan(root,plan_name)
    weekends,processed=[],[]
    weekend_keys=set()
    processed_keys=set()
    csv_bytes=lap_rows=weather_rows=sample_count=empty=unsupported=0
    for directory,season,event in weekend_specs:
        found=discover(directory,season=season,event=event)
        csv_bytes+=found.input_bytes
        if csv_bytes>MAX_CSV_BYTES or len(weekends)+len(found.complete)>MAX_WEEKENDS:
            raise BatchImportError("Weekend batch budget exceeded")
        empty+=found.empty_telemetry_files
        unsupported+=found.unsupported_telemetry_files
        for item in found.parse_all():
            identity=(item.season,item.event,item.session)
            if identity in weekend_keys:
                raise BatchImportError("Duplicate weekend scope in plan")
            weekend_keys.add(identity)
            lap_rows+=len(item.laps);weather_rows+=len(item.weather)
            if lap_rows>MAX_LAP_ROWS or weather_rows>MAX_WEATHER_ROWS:
                raise BatchImportError("Weekend record budget exceeded")
            weekends.append(item)
    # Keep the distinct source namespaces separate. Never match driver or
    # session identity on coincident names or numerical driver IDs.
    scopes,driver_codes,driver_numbers={},{},{}
    for directory,laps in processed_specs:
        items=read_processed_laps(directory,laps,confirm_private_authorization=True,env=env)
        for item in items:
            key=(item.provider_session_key,item.driver_code,item.lap_number)
            if key in processed_keys:
                raise BatchImportError("Duplicate processed lap scope in plan")
            processed_keys.add(key)
            scope=(item.season,item.event,item.session,item.provider_meeting_key,item.provider_circuit_key)
            if scopes.setdefault(item.provider_session_key,scope)!=scope:
                raise BatchImportError("Conflicting source session metadata in plan")
            code_key=(item.provider_session_key,item.driver_code)
            number_key=(item.provider_session_key,item.driver_number)
            if (driver_codes.setdefault(code_key,item.driver_number)!=item.driver_number
                    or driver_numbers.setdefault(number_key,item.driver_code)!=item.driver_code):
                raise BatchImportError("Conflicting source driver identities in plan")
            sample_count+=item.summary["sample_count"]
            if sample_count>MAX_PROCESSED_SAMPLES:
                raise BatchImportError("Processed sample budget exceeded")
            processed.append(item)
    if not weekends and not processed:
        raise BatchImportError("No selected data")
    return PreparedBatch(tuple(weekends),tuple(processed),_fingerprint(weekends,processed),empty,unsupported)


def verify_fingerprint(batch,expected):
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected) or expected!=batch.fingerprint:
        raise BatchImportError("Batch fingerprint changed; review a new dry run")
