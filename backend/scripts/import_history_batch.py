"""Validate a local multi-directory historical batch or apply its reviewed fingerprint."""
import argparse
import csv
import json
from pathlib import Path

from app.historical.batch_import import prepare_batch, verify_fingerprint, BatchImportError


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",required=True,type=Path,help="Authorized private root directory")
    parser.add_argument("--plan",required=True,help="Relative plan JSON path inside root")
    parser.add_argument("--confirm-private-authorization",action="store_true")
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--expected-fingerprint",help="Exact fingerprint from the reviewed dry run")
    args=parser.parse_args(argv)
    if args.apply!=bool(args.expected_fingerprint):
        parser.error("Apply requires the reviewed dry-run fingerprint; omit both for validation")
    try:
        if args.apply:
            from app.config.settings import settings
            from sqlalchemy.engine import make_url
            if (settings.environment!="development" or not settings.enable_private_weekend_history
                    or make_url(settings.database_url).host not in {"localhost","127.0.0.1","::1","postgres"}):
                raise BatchImportError("Apply requires opt-in private local development")
        batch=prepare_batch(args.root,args.plan,
            confirm_private_authorization=args.confirm_private_authorization)
        outcomes={"weekend":[item.summary()|{"status":"validated"} for item in batch.weekends],
                  "processed":[item.summary|{"status":"validated"} for item in batch.processed]}
        if args.apply:
            verify_fingerprint(batch,args.expected_fingerprint)
            from app.database.connection import SessionLocal
            from app.historical.batch_store import apply_batch
            from sqlalchemy.exc import SQLAlchemyError
            try:
                with SessionLocal.begin() as db:
                    outcomes=apply_batch(db,batch,expected_fingerprint=args.expected_fingerprint)
            except SQLAlchemyError as exc:
                raise BatchImportError("Database transaction failed") from exc
    except (ValueError,OSError,KeyError,TypeError,OverflowError,RecursionError,AttributeError,csv.Error):
        parser.exit(2,"Historical batch rejected; check private authorization, plan scopes, source files, fingerprint, bounds or storage conflicts.\n")
    print(json.dumps(batch.summary()|{"applied":args.apply,"outcomes":outcomes},allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
