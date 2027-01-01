"""Read-only qualification of authorized local processed TracingInsights JSON."""
import argparse
import json
from pathlib import Path

from app.live.staging.tracinginsights_review import review_tracinginsights


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", type=Path, required=True)
    parser.add_argument("--driver", action="append", required=True)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = review_tracinginsights(args.session, args.driver,
            confirm_private_authorization=args.confirm_private_authorization)
    except (ValueError, OSError, KeyError, TypeError, OverflowError, RecursionError, AttributeError):
        parser.exit(2, "Source review rejected: check authorization, private path, schema and bounds.\n")
    print(json.dumps(report, allow_nan=False))
    # Valid diagnostic, but this source format never passes the raw session replay gate.
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
