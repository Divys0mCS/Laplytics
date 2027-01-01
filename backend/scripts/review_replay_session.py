"""Review a named session's ordered, nonoverlapping private archive chunks."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.live.staging.session_replay import review_session_chunks
from app.live.staging.research_fixture import fictional_chunk, FIXTURE_ENV


def self_test():
    with TemporaryDirectory() as temp:
        samples = [fictional_chunk(Path(temp)/f"chunk-{i}", index=0, duration=3600, offset=i*900, seconds=900)
                   for i in range(4)]
        result = review_session_chunks([s.directory for s in samples], confirm_private_authorization=True, env=FIXTURE_ENV)
        result["classification"] = "fictional_full_session_virtual_clock"
        result["self_test_passed"] = result["assessment"] == "selected_manifest_full_window_passed"
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk", action="append", type=Path)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            if args.chunk or args.confirm_private_authorization:
                raise ValueError("Fictional self-test accepts no external chunks")
            result = self_test()
        else:
            if not args.chunk:
                raise ValueError("Explicit chronological chunks required")
            result = review_session_chunks(args.chunk, confirm_private_authorization=args.confirm_private_authorization)
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError):
        parser.exit(2, "Session review rejected. Check chunk chronology, scope, bounds and authorization.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["assessment"] == "selected_manifest_full_window_passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
