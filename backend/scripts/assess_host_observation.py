"""Privately assess a completed historical monitor log; no network or deployment."""
import argparse
import json
from pathlib import Path

from app.ops.host_evidence import evaluate_file
from app.ops.release_evidence import wrap, revision


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--release-revision", required=True)
    args = parser.parse_args(argv)
    try:
        revision(args.release_revision)
        report = evaluate_file(args.input, args.release_revision)
        result = wrap("host_observation", args.release_revision, report)
    except (ValueError, OSError, OverflowError, TypeError, RecursionError):
        parser.exit(2, "Host observation rejected. Check the private log, schema and revision.\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if report["assessment"] == "reviewable_host_observation" else 3


if __name__ == "__main__":
    raise SystemExit(main())
