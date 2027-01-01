"""Private aggregate report from an operator-authorized historical JSON file."""
import argparse
import json
from pathlib import Path
import sys

from app.prediction.historical.analysis import breakdown
from app.prediction.historical.audit import audit_dataset
from app.prediction.historical.dataset import load_private
from app.prediction.historical.model import qualify
from app.prediction.historical.readiness import readiness
from app.prediction.historical.shadow import replay_holdout


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path)
    parser.add_argument("--confirm-private-authorization",action="store_true",
                        help="attest access, retention and private model-training permission")
    parser.add_argument("--audit-only", action="store_true", help="Print aggregate input readiness without training")
    args=parser.parse_args(argv)
    if args.data is None:
        print(json.dumps(readiness(None),indent=2))
        return 2
    try:
        data,digest=load_private(args.data,confirm_private_authorization=args.confirm_private_authorization)
        audit = audit_dataset(data)
        if args.audit_only:
            print(json.dumps(audit | {"dataset_sha256": digest}, indent=2, allow_nan=False))
            return 0 if audit["local_training_prerequisites_passed"] else 3
        if not audit["local_training_prerequisites_passed"]:
            print(json.dumps(audit | {"dataset_sha256": digest}, indent=2, allow_nan=False))
            return 3
        result=qualify(data)
        shadow=replay_holdout(data,result)
        report=result.report|{"dataset_sha256":digest,"input_audit":audit,"diagnostics":breakdown(data,result),
                              "shadow":shadow,"readiness":readiness(result,shadow)}
    except (ValueError,OSError,OverflowError,RecursionError):
        # Validation exceptions can include raw private data. Do not print them.
        print("Private dataset rejected: check authorization, schema, event chronology and sample size.",file=sys.stderr)
        return 2
    print(json.dumps(report,indent=2,allow_nan=False))
    return 0 if result.gate_passed else 3


if __name__=="__main__":
    raise SystemExit(main())
