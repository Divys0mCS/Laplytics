"""Review private revision-bound evidence; no network, release, or model activation."""
import argparse
import asyncio
import json
from pathlib import Path

from app.live.staging.provider_validation import synthetic_self_test
from app.ops.release_evidence import read_private_report, revision, wrap
from app.ops.release_review import review
from app.prediction.historical.research_fixture import research_demo
from app.prediction.historical.research_review import full_review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--release-revision")
    for kind in ("provider-sample", "provider-session", "historical-model", "host-observation"):
        parser.add_argument("--"+kind, type=Path)
    args = parser.parse_args(argv)
    paths = {kind: getattr(args, kind) for kind in
             ("provider_sample", "provider_session", "historical_model", "host_observation")}
    if args.self_test:
        if args.release_revision is not None or any(paths.values()):
            parser.error("Synthetic self-test is separate from private release evidence")
        rev = "0"*40
        result = review(rev, {
            "provider_sample": wrap("provider_sample", rev, asyncio.run(synthetic_self_test())),
            "historical_model": wrap("historical_model", rev, full_review(research_demo())),
        })
        result.update(classification="synthetic_release_self_test", self_test_passed=(
            result["assessment"] == "blocked_pending_evidence"
            and result["evidence"]["provider_sample"]["status"] == "blocked"
            and result["evidence"]["historical_model"]["status"] == "blocked"
            and not result["release_approved"] and not result["production_live_enabled"]
            and not result["production_predictions_enabled"]))
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["self_test_passed"] else 1
    try:
        rev = revision(args.release_revision)
        envelopes = {kind: read_private_report(path) for kind, path in paths.items() if path is not None}
        result = review(rev, envelopes)
    except (ValueError, OSError, TypeError, OverflowError, RecursionError):
        parser.exit(2, "Release evidence rejected. Check the private reports and candidate revision.\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["assessment"] == "candidate_for_independent_review" else 3


if __name__ == "__main__":
    raise SystemExit(main())
