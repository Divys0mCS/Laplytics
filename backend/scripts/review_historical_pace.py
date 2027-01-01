"""Private historical model review or original synthetic self-test."""
import argparse
import json
from pathlib import Path

from app.ops.release_evidence import revision, wrap
from app.prediction.historical.dataset import load_private
from app.prediction.historical.research_fixture import research_demo
from app.prediction.historical.research_review import full_review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--self-test", action="store_true")
    group.add_argument("--data", type=Path)
    parser.add_argument("--release-revision", help="Bind real private review to a Git commit")
    parser.add_argument("--confirm-private-authorization", action="store_true",
                        help="Attest actual access, private retention and model-training permission")
    args = parser.parse_args(argv)
    if args.self_test:
        if args.confirm_private_authorization or args.release_revision is not None:
            parser.error("Synthetic self-test does not require a private authorization declaration")
        result = full_review(research_demo())
        batch, shadow = result["batch"], result["shadow"]
        result["self_test_passed"] = bool(batch and shadow and result["assessment"] == "synthetic_only"
            and not result["real_model_approved"] and not result["production_predictions_enabled"]
            and batch["partitions"]["holdout"]["scored_examples"] >= 100
            and shadow["forecast_accounting_passed"] and shadow["scored"] > 0)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["self_test_passed"] else 1
    try:
        if args.release_revision is not None:
            revision(args.release_revision)
        data, digest = load_private(args.data, confirm_private_authorization=args.confirm_private_authorization)
        result = full_review(data) | {"dataset_sha256": digest}
        output = wrap("historical_model", args.release_revision, result) if args.release_revision else result
    except (ValueError, OSError, OverflowError, RecursionError):
        parser.exit(2, "Private model review rejected. Check authorization, schema and local prerequisites.\n")
    print(json.dumps(output, indent=2, allow_nan=False))
    return 0 if result["assessment"] == "reviewable_private_candidate" else 3


if __name__ == "__main__":
    raise SystemExit(main())
