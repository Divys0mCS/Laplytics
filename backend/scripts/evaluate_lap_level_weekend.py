"""Private retrospective one-event lap-time evaluation; not Phase 16 acceptance."""
import argparse
import json
from pathlib import Path

from app.live.staging.lap_level_experiment import run_weekend


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--event", required=True)
    p.add_argument("--confirm-private-authorization", action="store_true")
    p.add_argument("--confirm-training-authorization", action="store_true")
    args = p.parse_args(argv)
    try:
        result = run_weekend(args.directory, season=args.season, event=args.event,
                    confirm_private_authorization=args.confirm_private_authorization,
                    confirm_training_authorization=args.confirm_training_authorization)
    except (ValueError, OSError, KeyError, TypeError, OverflowError, RecursionError):
        p.exit(2, "Lap-level experiment rejected: check private authorization, five-session scope, schema and chronology.\n")
    print(json.dumps(result, allow_nan=False))
    return 0  # successful exploratory run, never a production/cross-circuit gate


if __name__ == "__main__":
    raise SystemExit(main())
