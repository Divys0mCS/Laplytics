"""Inspect a private archive's measured coverage, gaps, duplicates and channel presence."""
import argparse
import json
from pathlib import Path

from app.live.staging.archive import load_archive
from app.live.staging.archive_quality import inspect_archive
from app.live.staging.config import replay_config


def load(directory, *, confirm_private_authorization):
    config = replay_config(directory/"manifest.json", confirm_private_authorization=confirm_private_authorization)
    position = directory/"position.json"
    packets = load_archive(config, car_data=directory/"car.json", location=directory/"location.json",
                           position=position if position.exists() else None)
    return config, packets


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        config, packets = load(args.archive, confirm_private_authorization=args.confirm_private_authorization)
        report = inspect_archive(config, packets)
    except (ValueError, OSError, TypeError, KeyError, RecursionError, OverflowError):
        parser.exit(2, "Historical archive inspection rejected. Check files and authorization.\n")
    print(json.dumps(report, allow_nan=False))
    return 0 if report["assessment"] == "coverage_passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
