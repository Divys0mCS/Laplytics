"""Review a named session's ordered, nonoverlapping private archive chunks."""
import argparse
import json
from pathlib import Path

from app.live.staging.session_replay import review_session_chunks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk", action="append", required=True, type=Path)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = review_session_chunks(args.chunk, confirm_private_authorization=args.confirm_private_authorization)
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError):
        parser.exit(2, "Session review rejected. Check chunk chronology, scope, bounds and authorization.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["assessment"] == "selected_manifest_full_window_passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
