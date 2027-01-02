# P25–P28: telemetry-first release readiness

These checkpoints extend the existing workspace without changing its UI,
public deployment settings, WebSocket schemas, or provider authorization gates.

| Phase | Offline completion criteria | Outstanding external gate |
| --- | --- | --- |
| P25 Historical data | Authorized local batch round-trip, repeat import, source-separated reads and dashboard checks | More authorized sessions/circuits and processed traces for broader coverage; separate review for any public dataset |
| P26 Ingestion | Fictional OpenF1- and SignalR-shaped observations normalize identically, with bounded buffer and explicit gap accounting | Provider permission, credentials and genuine active-session validation |
| P27 Streaming | Loopback multi-viewer acceptance, reconnect, slow client, rejected connection limits/origin and synthetic load/recovery | Real-session and deployed-host reliability, independent release review |
| P28 ML | Deferred; no model, routes, training, or predictions added | Authorized full-session training/evaluation dataset and separately reviewed ML PR |

## P25 — private historical validation

Use the plan, bounds and private approval check in
[historical batch import](historical-batch-import.md). From the backend
directory, with the disposable test environment and the private approval
reference configured locally:

```powershell
python -m scripts.verify_history_batch --root /path/to/private/history --plan plan.json --confirm-private-authorization
python tests/browser/private_history_batch_browser.py --root /path/to/private/history --plan plan.json --confirm-private-authorization
```

The first command validates an in-memory SQLite import and exact repeat;
it verifies catalog, coverage and representative source-separated detail
reads. The second uses a temporary SQLite database and the existing
historical HTTP routes and browser pages on authenticated loopback only.
It verifies all selected sessions and processed laps, limited to the
existing bounded import plan. It takes no screenshots, rejects external
browser requests and does not touch the configured database.
Do not commit private reports, source files or approval references.
Timing/weather CSVs are not continuous car traces; an empty telemetry
export supplies no samples. Multi-season coverage requires additional
authorized inputs.

For persistence in a separately configured private local database, use the
existing dry-run and fingerprinted apply workflow in the historical batch
import guide. These verification commands never enable private data on a
public host.

## P26 — offline provider parity

```powershell
python -m scripts.verify_offline_ingestion --seconds 30 --drivers 20 --hz 4 --gap-at 7 --gap-at 18
```

The bounded fictional test serializes matching car/location observations as
OpenF1 JSON and compressed SignalR-shaped fixtures, runs each through the
existing buffered provider lifecycle, and compares normalized input
digests and counts. It verifies duplicate/conflict/stale/invalid accounting
and explicit discarded observations at gaps. No credentials, external
network, source timing claims or actual provider checks are involved.

## P27 — streaming reliability

```powershell
python -m scripts.verify_offline_stream
python -m scripts.run_stage_soak --seconds 300 --drivers 20 --hz 4 --gap-at 60 --gap-at 150 --gap-at 240
python -m scripts.run_local_acceptance
```

The loopback test uses real WebSocket connections against the existing
staging router with both fictional adapters. It checks four viewers,
a rejected fifth viewer and wrong origin, slower consumption, reconnect,
gap state, and recovery. Synthetic load uses an accelerated clock by
default: it is not a wall-clock host observation or a provider benchmark.
The local acceptance runner includes these regression tests and nine
browser checks; opt-in PostgreSQL testing remains disposable only.

Keep public live production disabled until the genuine provider and host
evidence required by [release review](release-validation.md) is available.
The release reviewer must continue rejecting synthetic evidence for live
approval. These phases never activate a provider or perform a deployment.
