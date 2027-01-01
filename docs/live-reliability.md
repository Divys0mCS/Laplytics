# Phase 8 — Live staging reliability

Phase 8 extends the private operator stage with **original synthetic traffic only**.
It does not open a provider connection, add a public live endpoint, train a model,
or validate upstream F1 coverage or latency. Phase 7 access and real-data gates
remain unchanged.

## Run the aggregate reliability harness

Use the existing healthy local Compose deployment, after rebuilding from the
updated repository (no host Python is needed for the aggregate test):

```powershell
docker compose -p racepulse-historical up --build -d
docker compose -p racepulse-historical exec backend python -m scripts.run_stage_soak --seconds 900 --drivers 20 --hz 4 --gap-at 120 --gap-at 450 --gap-at 700
```

Or from `backend/` in the host Python environment used for Phase 7:

```powershell
python -m scripts.run_stage_soak --seconds 900 --drivers 20 --hz 4 --gap-at 120 --gap-at 450 --gap-at 700
```

Default mode is accelerated: 900 source-clock seconds are **not** a 15-minute
wall-clock soak. To test actual sustained operation on a particular machine,
add `--real-time` and leave the process running for the full session (plus
processing and reconnect delays). Start with 60 seconds, then perform 15-minute,
one-hour and longer local tests as needed. The allowed synthetic duration is
1–14,400 seconds, 1–24 fictional drivers, 1–10 car/location reports per
driver per source second, and up to three distinct, increasing interruption
seconds strictly within the run. Each second also produces position reports;
lap reports occur every 60 synthetic seconds. Real-time pacing waits between
ticks; processing and retry backoff can extend the elapsed wall time. It
is not a simulation of actual race dynamics.

The optional `--max-wall-seconds` caps wall-clock execution. A truncated
run fails acceptance rather than reporting completion. The command exits
nonzero on any violated check. Its JSON output contains counts and timings,
not raw telemetry, provider payloads or credentials. CI runs a bounded
180-source-second example and saves the JSON as the `stage-soak-evidence`
artifact. The test does not connect to PostgreSQL or the network.

## Test longer runs in the private dashboard

Host terminal, in the virtual environment with `requirements.txt` installed,
from `backend/`:

```powershell
python -m scripts.run_live_stage --mode soak --soak-seconds 900 --soak-drivers 20 --soak-hz 4 --gap-at 120 --gap-at 450 --gap-at 700
```

Open http://127.0.0.1:8765/ immediately. The viewer identifies the source as a
synthetic soak. It displays connection attempts, retries, received packets,
duplicates, accepted reports, stale/conflicting/invalid counts, elapsed seconds,
receipt age and the terminal outcome. A deliberate interruption clears current
data and charts and skips a synthetic tick. It does not backfill missing
packets. The ordinary 36-second fixture remains available.

The private aggregate `/api/stage/health` URL is
http://127.0.0.1:8765/api/stage/health. It returns 503 on a failed source and
200 for other states, including normal completion; the response's status and
stop reason distinguish running from terminal states. It is not a public
readiness endpoint. The operator app still enforces loopback peer, Host and
Origin checks and a maximum of four simultaneous WebSocket viewers. Never
proxy, tunnel or publish it. Its process-local state disappears on restart.

## Acceptance and limits

- Exact accounting: each emitted report is accepted, a duplicate, conflicting,
  stale, or invalid; received totals equal emitted totals.
- All requested discontinuities counted, each gap clears state, and the source
  skips one tick. Retries are limited and the source never rewinds.
- Per-driver traces (240), lap reports (128), latest channels (two), positions
  (one), and sampled JSON snapshots (1 MiB) remain within configured limits.
- The p95 probe latency uses the most recent 512 local snapshot serialization
  measurements (sampled once per source second, after resets and at the end).
  It excludes WebSocket transit, upstream delay, browser render time and
  operating-system scheduling. No throughput or latency SLA is asserted.
- Independent real loopback WebSocket tests check four viewers, rejection of
  a fifth, reconnect, shared-source progress and visible clearing/recovery.
- Real model inference and training eligibility remain disabled; no provider
  evidence has been validated.

Keep the historical app and its database running separately. For existing
Compose installations, **preserve your original .env**. PostgreSQL initializes
its role password only when creating a new data volume; generating a different
local password does not automatically rotate an existing role. If the backend
fails with PostgreSQL 28P01, restore the original local password or use an
authorized local database password rotation; do not delete the database volume
to troubleshoot. Inspect `docker compose -p racepulse-historical logs --tail=100 backend`
without sharing secrets.

## Remaining real-world acceptance

This phase cannot certify continuous hosting or genuine upstream ingestion.
Perform a real-time wall-clock test on the intended host; measure host CPU,
memory, thermal and sleep behavior, actual network and viewer latency and
source continuity with authorized data. Validate an active real provider
session, its allowed field semantics, processing/retention/redistribution
rights and reconnect behavior separately. Any gap must remain explicit until
authorized backfill is implemented and tested. The Phase 6 real-data model
evaluation and production deployment are still gated. Do not treat simulated
success as real F1 validation.
