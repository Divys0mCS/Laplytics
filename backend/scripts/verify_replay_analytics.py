"""Cross-check private replay analytics against independently interpreted raw records."""
import argparse
import json
from pathlib import Path

from app.live.staging.archive_compare import verify_analytics
from scripts.inspect_replay_archive import load


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--driver", required=True, type=int)
    parser.add_argument("--reference", required=True, type=int)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        config, packets = load(args.archive, confirm_private_authorization=args.confirm_private_authorization)
        result = verify_analytics(config, packets, driver=args.driver, reference=args.reference)
    except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError):
        parser.exit(2, "Historical analytics cross-check rejected. Check archive and driver scope.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["assessment"] == "passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
