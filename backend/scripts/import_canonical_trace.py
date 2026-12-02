"""Store an OpenF1 export against an existing RacePulse lap."""

import argparse
import json
from pathlib import Path

from pydantic import BaseModel, Field, PositiveInt

from app.database.connection import SessionLocal
from app.database.models import LapModel
from app.schemas.canonical_telemetry import TelemetrySample
from app.schemas.telemetry import TraceSample
from scripts.import_telemetry import MAX_SAMPLES_PER_LAP, upsert_trace

MAX_FILE_BYTES = 16 * 1024 * 1024


class ExportManifest(BaseModel):
    sample_count: PositiveInt
    source_session_key: PositiveInt
    source_driver_number: PositiveInt
    source_lap_number: PositiveInt


class LapExport(BaseModel):
    manifest: ExportManifest
    samples: list[TelemetrySample] = Field(min_length=2, max_length=MAX_SAMPLES_PER_LAP)


def store_export(db, payload):
    export = LapExport.model_validate(payload)
    first = export.samples[0]
    lap = db.get(LapModel, first.lap_id) if first.lap_id is not None else None
    source = export.manifest
    if lap is None or lap.lap_number != source.source_lap_number:
        raise ValueError("Export must identify an existing RacePulse lap with the same lap number")
    if len(export.samples) != source.sample_count:
        raise ValueError("Manifest sample count does not match the export")

    samples = []
    previous_time = -1
    record_ids = set()
    for sample in export.samples:
        if (sample.session_id, sample.driver_id, sample.lap_id) != (
            lap.session_id, lap.driver_id, lap.lap_id
        ):
            raise ValueError("Sample identity does not match its RacePulse lap")
        if sample.source != "openf1/car_data" or sample.source_record_id in record_ids:
            raise ValueError("Expected unique OpenF1 car observations")
        record_ids.add(sample.source_record_id)
        elapsed = sample.lap_elapsed_ms
        if elapsed is None or elapsed <= previous_time:
            raise ValueError("Lap elapsed times must be strictly increasing")
        previous_time = elapsed
        if sample.speed_kph is None:
            continue
        fields = {
            key: getattr(sample, key)
            for key in TraceSample.model_fields
            if key != "elapsed_seconds"
        }
        trace_sample = TraceSample(**fields, elapsed_seconds=elapsed / 1000)
        samples.append(trace_sample.model_dump(exclude_none=True))

    if len(samples) < 2:
        raise ValueError("At least two observations with speed are required")
    label = f"OpenF1 · session {source.source_session_key} · car {source.source_driver_number}"
    upsert_trace(db, lap.lap_id, label, samples)
    return len(samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    args = parser.parse_args()
    try:
        with args.export.open("rb") as handle:
            content = handle.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("Export exceeds the import size limit")
        payload = json.loads(content)
        with SessionLocal.begin() as db:
            count = store_export(db, payload)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Import failed: {exc}\n")
    print(f"Stored {count} speed observations")


if __name__ == "__main__":
    main()
