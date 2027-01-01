"""Explicit authorized source sample validator or offline synthetic self-test."""
import argparse
import asyncio
import json
from pathlib import Path
from datetime import datetime, timezone

from app.ops.release_evidence import revision, wrap
from app.live.staging.release_scope import run_context

from app.live.staging.config import provider_config
from app.live.staging.provider_validation import preflight, synthetic_self_test, validate_provider


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Synthetic only; no provider contact")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--session-review", action="store_true", help="Sustained private 30-minute to six-hour review")
    parser.add_argument("--release-revision", help="Bind a private run report to an explicit Git commit")
    parser.add_argument("--preflight-only", action="store_true", help="Check configuration, never contact provider")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--confirm-aggregate-validation", action="store_true")
    parser.add_argument("--confirm-clock-synchronized", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        if (args.manifest or args.seconds is not None or args.preflight_only or args.confirm_private_authorization
            or args.confirm_aggregate_validation or args.confirm_clock_synchronized or args.release_revision or args.session_review):
            parser.error("Self-test cannot be combined with provider options")
        result = asyncio.run(synthetic_self_test())
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["self_test_passed"] else 1
    if not (args.manifest and args.confirm_private_authorization and args.confirm_aggregate_validation
            and args.confirm_clock_synchronized):
        parser.error("Provider mode needs an explicit manifest and all three confirmations")
    seconds = 120 if args.seconds is None else args.seconds
    try:
        if args.session_review and (args.seconds is None or not (args.preflight_only or args.release_revision)):
            raise ValueError("Explicit sustained duration and release revision required")
        if args.release_revision is not None:
            revision(args.release_revision)
            if args.preflight_only:
                raise ValueError("Preflight is not release evidence")
        config = provider_config(args.manifest, confirm_private_authorization=True)
        ready = preflight(config, seconds, session_review=args.session_review)
        import paho.mqtt.client  # Optional dependency, fail before any network attempt.
        started = datetime.now(timezone.utc)
        result = ready if args.preflight_only else asyncio.run(validate_provider(
            config, seconds, clock_confirmed=True, session_review=args.session_review))
        if args.release_revision is not None:
            ended = datetime.now(timezone.utc)
            result = result | {"run_context": run_context(config.manifest, started, ended)}
        kind = "provider_session" if args.session_review else "provider_sample"
        output = wrap(kind, args.release_revision, result) if args.release_revision else result
    except (ValueError, OSError, ImportError, RecursionError):
        parser.exit(2, "Provider validation prerequisites rejected. Check local authorization, manifest, clock, token and runtime.\n")
    # The only provider output is the aggregate review report. No raw packet logging.
    print(json.dumps(output, indent=2, allow_nan=False))
    return 0 if args.preflight_only or result["assessment"] in {"reviewable_private_sample", "reviewable_private_session"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
