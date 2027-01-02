"""Validate a private recording using the unchanged decoder, entirely offline."""
import argparse
from pathlib import Path

from app.live.staging.signalr_capture import read_signalr_capture
from app.live.staging.providers import signalr_frames


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--confirm-private-authorization", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        with read_signalr_capture(args.capture) as (manifest, envelopes):
            count = observations = 0
            for envelope in envelopes:
                observations += len(signalr_frames(envelope, manifest))
                count += 1
        if not count:
            raise ValueError("No validated captured envelopes")
        print(f"Validated {count} envelopes and {observations} observations (offline)")
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        parser.exit(2, "Capture rejected: invalid, incomplete or outside declared scope.\n")


if __name__ == "__main__":
    main()
