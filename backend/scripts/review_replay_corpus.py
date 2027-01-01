"""Review separately scoped historical archives across declared circuits; no ML."""
import argparse
import json
from pathlib import Path

from app.live.staging.corpus import CorpusSample, review_corpus


def parse_samples(values):
    return tuple(CorpusSample(int(circuit), Path(directory)) for circuit, directory in values)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", nargs=2, action="append", required=True, metavar=("CIRCUIT_KEY", "ARCHIVE"))
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = review_corpus(parse_samples(args.sample), confirm_private_authorization=args.confirm_private_authorization)
    except (ValueError, TypeError, OSError, KeyError, OverflowError, RecursionError):
        parser.exit(2, "Multi-session review rejected. Check archive identity, declared circuit and authorization.\n")
    print(json.dumps(report, allow_nan=False))
    return 0 if report["assessment"] == "coverage_passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
