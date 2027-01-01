"""Benchmark one short private historical archive using a real local WebSocket viewer."""
import argparse
import json
from pathlib import Path

from app.live.staging.archive_benchmark import benchmark_archive
from scripts.inspect_replay_archive import load


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--driver", required=True, type=int)
    parser.add_argument("--reference", type=int)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        config, packets = load(args.archive, confirm_private_authorization=args.confirm_private_authorization)
        result = benchmark_archive(config, packets, driver=args.driver, reference=args.reference)
    except Exception:
        parser.exit(2, "Private replay benchmark rejected or interrupted. Check archive, driver and local networking.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["websocket"]["completed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
