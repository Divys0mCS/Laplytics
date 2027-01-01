"""Review private historical replay coverage, analytics and local benchmark in one run."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import discover_session
from app.live.staging.archive_fetch import save_archive
from app.live.staging.archive_quality import inspect_archive
from app.live.staging.archive_compare import verify_analytics
from app.live.staging.archive_benchmark import benchmark_archive
from app.live.staging.config import StageConfig, REPLAY_SOURCE
from app.live.staging.archive import load_archive
from scripts.inspect_replay_archive import load


def review(config, packets, *, driver, reference, synthetic=False):
    quality = inspect_archive(config, packets)
    comparison = verify_analytics(config, packets, driver=driver, reference=reference)
    benchmark = benchmark_archive(config, packets, driver=driver, reference=reference)
    ingestion, ws = benchmark["ingestion"], benchmark["websocket"]
    passed = (quality["assessment"] == "coverage_passed" and comparison["assessment"] == "passed"
              and ws["completed"] and ingestion["records"] == ws["records_received"] == quality["raw_records"]
              and ingestion["accepted"] == ws["accepted"] == quality["unique_records"]
              and not ingestion["conflicts"] and not ingestion["stale"])
    return {"classification": "synthetic_self_test" if synthetic else "private_historical_archive_review",
            "assessment": "synthetic_only" if synthetic else "private_review_passed" if passed else "review_limited",
            "self_test_passed": passed if synthetic else False, "private_review_passed": passed and not synthetic,
            "quality": quality, "comparison": comparison, "benchmark": benchmark,
            "archive_provenance_independently_verified": False, "source_accuracy_verified": False,
            "provider_connection_verified": False, "production_live_enabled": False, "real_ml_enabled": False}


def self_test():
    """Generated fictional data only; no networking beyond the local test socket."""
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    manifest = discover_session(REPLAY_SOURCE,
        [dict(session_key=42, meeting_key=7, session_name="Fictional P14 acceptance",
              date_start=start.isoformat(), date_end=(start+timedelta(minutes=1)).isoformat())],
        [dict(session_key=42, driver_number=n, full_name=f"Example driver {n}") for n in (11, 22)], session_key=42)
    config = StageConfig(manifest, SourceMode.REPLAY,
        LiveAccessPolicy(provider_approved=True, persistence_approved=True, approval_reference="synthetic test only"))
    data = {"car": [], "location": []}
    for t in range(12):
        for i, driver in enumerate((11, 22)):
            row = dict(session_key=42, meeting_key=7, driver_number=driver,
                       date=(start+timedelta(seconds=t)).isoformat())
            data["car"].append(dict(row, speed=200+i*10+t, throttle=90, brake=0, n_gear=6, rpm=10000))
            data["location"].append(dict(row, x=t*10, y=i*20+t))
    with TemporaryDirectory() as directory:
        archive = Path(directory)/"archive"
        save_archive(config, data, archive)
        packets = load_archive(config, car_data=archive/"car.json", location=archive/"location.json")
        return review(config, packets, driver=11, reference=22, synthetic=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--driver", type=int)
    parser.add_argument("--reference", type=int)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            if any(x is not None for x in (args.archive, args.driver, args.reference)) or args.confirm_private_authorization:
                raise ValueError("Self-test uses fictional records only")
            result = self_test()
        else:
            if None in (args.archive, args.driver, args.reference):
                raise ValueError("Explicit archive and distinct driver pair required")
            config, packets = load(args.archive, confirm_private_authorization=args.confirm_private_authorization)
            result = review(config, packets, driver=args.driver, reference=args.reference)
    except Exception:
        parser.exit(2, "Private replay review rejected or interrupted. Check archive, authorization, driver and networking.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["self_test_passed"] or result["private_review_passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
