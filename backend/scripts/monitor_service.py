"""Finite local service monitoring; output contains only coarse health and timings."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from time import monotonic, sleep
from uuid import uuid4

from app.ops.release_evidence import revision

from app.ops.monitor import AlertWindow, probe


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", choices=("historical", "stage"), default="historical")
    parser.add_argument("--port", type=int)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--alert-after", type=int, default=3)
    parser.add_argument("--release-revision", help="Bind a historical host observation run to a Git commit")
    args = parser.parse_args(argv)
    port = args.port if args.port is not None else (8000 if args.service == "historical" else 8765)
    if not (1024 <= port <= 65535 and 1 <= args.samples <= 3600 and 2 <= args.interval <= 60
            and 1 <= args.alert_after <= 10):
        parser.error("Invalid bounded probe configuration")
    if args.release_revision is not None:
        try:
            revision(args.release_revision)
            if args.service != "historical":
                raise ValueError("Host observation requires historical health checks")
        except ValueError:
            parser.error("Invalid host observation revision or service")
    identity = str(uuid4())
    start = monotonic()
    window = AlertWindow(args.alert_after)
    for i in range(args.samples):
        sample = probe(args.service, port)
        row = asdict(sample) | {"timestamp": datetime.now(timezone.utc).isoformat(),
                               "sample": i + 1, "transition": window.observe(sample)}
        if args.release_revision:
            row.update(classification="local_host_observation", release_revision=args.release_revision,
                       run_id=identity, requested_samples=args.samples, interval_seconds=args.interval,
                       elapsed_ms=round((monotonic()-start)*1000))
        print(json.dumps(row), flush=True)
        if i + 1 < args.samples:
            sleep(args.interval)
    return 0 if sample.status == "healthy" else 3


if __name__ == "__main__":
    raise SystemExit(main())
