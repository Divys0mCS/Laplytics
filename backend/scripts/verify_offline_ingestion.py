"""Run the bounded fictional adapter parity acceptance without credentials."""
import argparse
import asyncio
import json

from app.live.staging.offline_acceptance import verify_adapter_parity
from app.live.staging.soak_source import SoakSpec


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--drivers", type=int, default=20)
    parser.add_argument("--hz", type=int, default=4)
    parser.add_argument("--gap-at", type=int, action="append", default=[])
    args = parser.parse_args(argv)
    try:
        spec = SoakSpec(args.seconds, args.drivers, args.hz, tuple(args.gap_at))
        result = asyncio.run(verify_adapter_parity(spec))
    except ValueError:
        parser.exit(2, "Invalid offline fixture configuration.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
