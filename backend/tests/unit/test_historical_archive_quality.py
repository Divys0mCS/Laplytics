from dataclasses import replace
from datetime import timedelta
import json

from app.live.staging.archive import ArchivedPacket, load_archive
from app.live.staging.archive_quality import inspect_archive
from test_historical_archive_fetch import transport, run, save_archive, START, NOW


def dataset(tmp_path):
    _, mock = transport()
    config, data = run(mock)
    for name, rows in data.items():
        data[name] = [dict(row, date=(START+timedelta(seconds=t)).isoformat()) for t in range(12) for row in rows]
    path = tmp_path/"archive"
    save_archive(config, data, path, now=NOW)
    return config, load_archive(config, car_data=path/"car.json", location=path/"location.json", now=NOW)


def test_quality_complete_unique_coverage_and_scope(tmp_path):
    config, packets = dataset(tmp_path)
    report = inspect_archive(config, packets, now=NOW)
    assert report["assessment"] == "coverage_passed"
    assert report["raw_records"] == report["unique_records"] == 48
    assert report["drivers"][0]["car_data"]["complete_samples"] == 12
    assert report["drivers"][0]["position"]["samples"] == 0
    assert report["drivers"][0]["car_data"]["max_gap_s"] == 1
    assert not any(report[k] for k in ("source_accuracy_verified", "original_receipt_verified", "production_live_enabled", "real_ml_enabled"))


def test_quality_duplicate_and_conflict(tmp_path):
    config, packets = dataset(tmp_path)
    duplicate = packets[0]
    raw = json.loads(duplicate.payload)
    raw["speed"] = 201
    changed = replace(duplicate, payload=json.dumps(raw).encode())
    report = inspect_archive(config, packets + (duplicate, changed), now=NOW)
    assert report["duplicates"] == report["conflicts"] == 1
    assert report["assessment"] == "coverage_limited"


def test_missing_driver_and_warning_never_pass(tmp_path):
    config, packets = dataset(tmp_path)
    filtered = tuple(p for p in packets if json.loads(p.payload)["driver_number"] == 11)
    car = next(p for p in filtered if p.topic == "v1/car_data")
    row = json.loads(car.payload)
    row["speed"] = 450
    row["rpm"] = None
    altered = tuple(replace(p, payload=json.dumps(row).encode()) if p == car else p for p in filtered)
    report = inspect_archive(config, altered, now=NOW)
    assert report["assessment"] == "coverage_limited"
    assert report["drivers"][0]["car_data"]["channels"]["rpm"]["missing"] == 1
    assert report["drivers"][0]["car_data"]["channels"]["speed_kph"]["outside_diagnostic_envelope"] == 1
    assert report["drivers"][1]["car_data"]["samples"] == 0
