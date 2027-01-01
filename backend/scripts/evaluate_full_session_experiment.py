"""Run an explicit authorized offline experiment or original fictional self-test."""
import argparse
import json
from pathlib import Path

from app.live.staging.archive_fetch import REPO, PRIVATE
from app.live.staging.experiment_scope import read_plan
from app.live.staging.experiment_features import prepare_experiment
from app.live.staging.experiment_evaluation import fictional_experiment, run_experiment
from app.live.staging.research_features import research_authority


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--plan",type=Path)
    parser.add_argument("--confirm-private-authorization",action="store_true")
    parser.add_argument("--confirm-training-authorization",action="store_true")
    parser.add_argument("--confirm-untouched-test",action="store_true")
    args=parser.parse_args(argv)
    try:
        if args.self_test:
            if args.plan or args.confirm_private_authorization or args.confirm_training_authorization or args.confirm_untouched_test:
                raise ValueError("Fictional self-test accepts no external scope")
            result=fictional_experiment()
        else:
            if not (args.plan and args.confirm_private_authorization and args.confirm_untouched_test):
                raise ValueError("Explicit private plan and untouched test confirmation required")
            authority=research_authority(confirm_training_authorization=args.confirm_training_authorization)
            plan=args.plan.resolve()
            if plan.is_relative_to(REPO) and not plan.is_relative_to(PRIVATE):
                raise ValueError("Use ignored private experiment directory")
            scopes=read_plan(plan,authority=authority)
            dataset,scope=prepare_experiment(scopes,authority=authority,confirm_private_authorization=True)
            result=run_experiment(dataset,authority=authority,confirm_untouched=True,ledger=plan.parent/".laplytics-holdout-ledger")
            result.update(observations=scope["observations"],selected_manifest_sessions=len(scope["sessions"]))
    except (ValueError,OSError,KeyError,TypeError,OverflowError,RecursionError):
        parser.exit(2,"Experiment rejected: verify authorization, complete-session coverage, group isolation and untouched test scope.\n")
    print(json.dumps(result,allow_nan=False))
    return 0 if result.get("self_test_passed") or result["assessment"]=="offline_candidate_improved" else 3


if __name__=="__main__":
    raise SystemExit(main())
