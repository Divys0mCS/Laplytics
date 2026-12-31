"""Run the original synthetic load and recovery harness; print aggregate JSON."""
import argparse
import asyncio
import json

from app.live.staging.soak_runner import run_soak
from app.live.staging.soak_source import SoakSpec


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--drivers", type=int, default=20)
    parser.add_argument("--hz", type=int, default=4)
    parser.add_argument("--gap-at", type=int, action="append", default=[])
    parser.add_argument("--real-time", action="store_true")
    parser.add_argument("--max-wall-seconds", type=float)
    args = parser.parse_args(argv)
    try:
        spec = SoakSpec(args.seconds, args.drivers, args.hz, tuple(args.gap_at), args.real_time)
        if args.max_wall_seconds is not None and not 0 < args.max_wall_seconds <= 21600:
            raise ValueError("Invalid wall runtime")
        result = asyncio.run(run_soak(spec, max_wall_seconds=args.max_wall_seconds))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
