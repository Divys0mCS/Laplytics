"""Verify an authorized local historical import using a disposable database only."""
import argparse
import csv
import json
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.historical.batch_acceptance import verify_batch
from app.historical.batch_import import prepare_batch


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    try:
        batch = prepare_batch(args.root, args.plan,
                              confirm_private_authorization=args.confirm_private_authorization)
        report = verify_batch(batch)
    except (ValueError, OSError, KeyError, TypeError, OverflowError, RecursionError,
            AttributeError, csv.Error, SQLAlchemyError):
        parser.exit(2, "Private historical acceptance rejected; check authorization, inputs, bounds and storage contract.\n")
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
