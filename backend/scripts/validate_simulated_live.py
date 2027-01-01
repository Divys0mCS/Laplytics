"""Validate fictional wall-clock telemetry through four local WebSocket viewers."""
import argparse
import asyncio
import json

from app.live.staging.simulated_acceptance import simulated_live_trial


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds",type=int,default=120)
    parser.add_argument("--drivers",type=int,default=20)
    parser.add_argument("--hz",type=int,default=4)
    parser.add_argument("--gap-at",type=int,action="append")
    args=parser.parse_args(argv)
    gaps=tuple(args.gap_at) if args.gap_at is not None else (args.seconds//3,2*args.seconds//3)
    try:
        result=asyncio.run(simulated_live_trial(seconds=args.seconds,drivers=args.drivers,hz=args.hz,gaps=gaps))
    except (ValueError,OSError,TimeoutError):
        parser.exit(2,"Synthetic loopback trial rejected or interrupted. No provider connection was attempted.\n")
    print(json.dumps(result,allow_nan=False))
    return 0 if result["passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
