"""Evaluate a private authorized offline research corpus, or fictional self-test only."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.live.staging.research_dataset import prepare_dataset
from app.live.staging.research_evaluation import evaluate_dataset
from app.live.staging.research_features import ResearchAuthority, research_authority
from app.live.staging.research_fixture import fictional_chunk, FIXTURE_ENV
from scripts.review_replay_corpus import parse_samples


def self_test():
    authority = ResearchAuthority(fictional_self_test=True)
    with TemporaryDirectory() as temp:
        samples = [fictional_chunk(Path(temp)/f"session-{n}",index=n,duration=60,offset=0,seconds=60)
                   for n in range(3)]
        dataset = prepare_dataset(samples, authority=authority, confirm_private_authorization=True, env=FIXTURE_ENV)
        return evaluate_dataset(dataset, authority=authority)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", nargs=2, action="append", metavar=("CIRCUIT_KEY", "ARCHIVE"))
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--confirm-training-authorization", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            if args.sample or args.confirm_private_authorization or args.confirm_training_authorization:
                raise ValueError("Fictional self-test accepts no external archive")
            result = self_test()
        else:
            # Explicit specific rights require both a nonsecret reference and affirmations.
            # This is not a tool to obtain or verify permission.
            authority = research_authority(confirm_training_authorization=args.confirm_training_authorization)
            if not args.confirm_private_authorization or not args.sample:
                raise ValueError("Explicit private authorized samples required")
            dataset = prepare_dataset(parse_samples(args.sample), authority=authority,
                                      confirm_private_authorization=args.confirm_private_authorization)
            result = evaluate_dataset(dataset, authority=authority)
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError):
        parser.exit(2, "Offline model review blocked or rejected. Specific training/evaluation rights, scoped quality data and isolated groups are required.\n")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["self_test_passed"] or result["offline_candidate_improved"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
