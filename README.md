# Laplytics

<img src="backend/app/web/laplytics-logo.webp" alt="Laplytics logo" width="220">

Laplytics is a historical motorsport telemetry explorer and Python analysis toolkit. This release stores lap timing and distance-based speed traces in PostgreSQL, serves them through FastAPI, and renders a two-lap comparison in the browser.

## Historical release

The explorer compares two recorded laps by speed, lap and sector times,
and estimated time gap by distance. It shows where shared coverage ends
and exports the estimated delta to CSV. The historical release includes a
Silverstone OpenF1 import preset and a synthetic demo.

## Run locally with Docker Compose

1. Copy `.env.example` to `.env`.
2. Run `python -c "import secrets; print(secrets.token_hex(32))"` twice and fill in `POSTGRES_PASSWORD` and `SECRET_KEY` with the two different values. Use a hexadecimal PostgreSQL password for the Compose connection URL.
3. From the repository root run:

   ```sh
   docker compose -p racepulse-historical up --build -d
   docker compose -p racepulse-historical ps
   ```

4. Open <http://localhost:8000/>. The API reference is at <http://localhost:8000/docs>. The API binds to loopback and the database stays on the internal Compose network. The Compose API is read-only over HTTP. Import through the CLI.

### Verify the real Silverstone demo

From the repository root, run the following with the backend healthy.
If your local database already contains the Silverstone pair, start with
the second command.

```sh
docker compose -p racepulse-historical exec backend python -m scripts.import_silverstone --apply
docker compose -p racepulse-historical exec backend python -m scripts.check_silverstone
```

Select Max Verstappen's 2024 British Grand Prix qualifying laps 20 and 23.
With lap 20 as primary, the recorded timing difference is −0.147 s.
The estimated-distance chart stops at the shared coverage boundary. Use
its slider to inspect a point or download the plotted values as CSV.
The estimate begins at each lap's first sample and can differ from the
recorded finish-line difference. The preset targets this qualifying pair.
See [OpenF1 import notes](docs/openf1-export.md) for manual imports.

### Load the synthetic demo

Run these after the backend is healthy:

```sh
docker compose -p racepulse-historical exec backend python -m scripts.seed_historic_data --season 2024 --round 10 --sessions RACE --yes
docker compose -p racepulse-historical exec backend python -m scripts.import_telemetry data/sample/historical_demo_traces.csv --season 2024 --round 10 --session RACE --source "Synthetic demo"
```

Reload the explorer and select primary and comparison laps. The demo samples are illustrative fixtures that use real event and driver names. They are unsuitable for an F1 performance study.

### Import your own historical data

The timing and trace CSVs must describe the same season, round, session, driver names, and lap numbers.

- The [timing importer](backend/scripts/seed_historic_data.py) documents the lap CSV fields. Pass `--csv /path/to/laps.csv` explicitly for external data. It supports `--dry-run`, which opens a database transaction and rolls it back.
- The trace importer takes a CSV with `driver_name,lap_number,distance_m,speed_kph`. Optional columns are `elapsed_seconds,throttle_pct,brake_pct,gear,rpm`. Include at least two points per lap, in increasing distance order. Missing optional values may be blank. Use `--source` to identify your data. The importer atomically inserts or replaces each selected lap's trace.
- With Compose, copy the inputs with `docker compose -p racepulse-historical cp ./laps.csv backend:/tmp/laps.csv` and `docker compose -p racepulse-historical cp ./trace.csv backend:/tmp/trace.csv`. Then use those paths in the same CLI commands as the demo, changing the event arguments and source label to match the inputs. On a host install, set `DATABASE_URL` and `SECRET_KEY` before running the commands from `backend/`.

## Verification

For host development use Python 3.12, install `backend/requirements.txt`, set a development PostgreSQL URL and a development secret, then run from `backend/`:

```sh
python -m alembic upgrade head
python -m pytest tests/unit -q
python -m uvicorn app.main:app
```

The unit suite includes an in-memory import-to-API smoke test. PostgreSQL integration tests use the isolated database configuration in the CI workflow and [development guide](docs/development.md). Keep the destructive integration reset explicitly disabled outside isolated test databases.

## Deployment status

This is a local historical telemetry release. The Compose setup targets a single private instance. Before exposing it publicly, verify the container build and migration against the target PostgreSQL version, review the data redistribution terms for your inputs, configure TLS and access controls at the proxy, and establish database backups. Run migrations as a dedicated deploy step for multi-replica deployments. Back up before rollback because the old schema requires all sector times.

The Python descriptive analytics modules remain available. The project prioritizes historical telemetry coverage, followed by authorized real-time ingestion and WebSocket streaming. See [PLAN.md](PLAN.md) for the current roadmap.

## Historical explorer upgrade checklist

Use the Silverstone demo above to test the new controls in one run:

1. Filter the loaded laps with `qualifying verstappen`.
2. Select laps 20 and 23 and confirm the recorded difference is −0.147 s.
3. Swap laps and confirm the recorded difference changes to +0.147 s.
4. Reload or copy the view link to restore a selection present in the first
   page of loaded laps. The localhost link is for this installation.
5. Switch between available speed, throttle, brake, gear and RPM channels.
   Brake state and brake application are displayed separately.
6. Check the reading counts and coverage. The speed overlay breaks at
   missing readings and timed gaps above one second.
7. Download the telemetry CSV and check the selected lap IDs and units in
   the column names. Missing readings appear as empty cells.
8. Check the estimated distance delta, its cursor, and its separate CSV.

## Browse OpenF1 history in the explorer

Start the local Compose app and open http://localhost:8000. Under **Browse
OpenF1 history**, enter a season from 2023 onward and click **Load sessions**.
Select a completed session, two driver/team entries, and one timed lap for
each. Click **Load and compare laps**. For a first check, use 2024 Silverstone
Qualifying and choose Verstappen and Norris. Then try a different event.

The backend fetches OpenF1 data when requested and keeps a bounded in-memory
cache with ten-minute windows. Comparisons appear in the explorer for the
current browser page. Keep a CSV if you need to retain the telemetry.
Existing PostgreSQL imports still work after refresh. OpenF1 requests
require internet access from the backend container. Some timed laps lack
usable car telemetry. A public deployment requires a separate data rights
review and provider request controls.

### Public launch preparation

The historical browser shares identical in-flight OpenF1 requests and caches
successful responses for ten minutes. Each backend process permits up to two
concurrent upstream requests and applies rolling limits of three requests per
second and 30 per minute. When capacity is reached, the browser displays a
retry message. These limits cover browser API requests through this process.

In production mode, online browsing requires ENABLE_PUBLIC_OPENF1=true.
Enable it only after confirming the deployment's data permissions. A
multi-worker deployment needs a shared upstream budget and anonymous users
need a request limit at the public ingress. Validate these in staging before
opening access.

See the [public release runbook](docs/public-release.md) for data-use approval,
staging checks, operational limits, and rollback.

### Upgrading from RacePulse

Laplytics is the new name for RacePulse. Continue using the Compose project
name `racepulse-historical` and copy your existing local `.env` alongside
`docker-compose.yml` to reuse the existing database volume.

## Live ingestion development (Phase 2)

The separate replay-first pipeline accepts normalized car and location events
from a deliberately synthetic fixture, detects duplicates/conflicts, and
reports recovery/ingestion counters. It is not an active F1 live feed and
is not started by FastAPI. Historical routes and storage are unchanged.
See [live telemetry development](docs/live-telemetry.md) for verification,
provider approvals, migration safeguards and the remaining live milestones.

### Phase 3 — synthetic live streaming (development only)

See [live streaming protocol and local acceptance](docs/live-streaming.md)
for the opt-in WebSocket fixture, resume semantics, diagnostics and limitations.
The historical explorer and production read-only API remain unchanged.

### Phase 4 — live dashboard

See [live dashboard guide](docs/live-dashboard.md). The local feature flag
exposes a separate 36-second synthetic circuit fixture and a responsive
dashboard with timing, position, telemetry traces, analytics and reconnect.
No live F1 feed is connected.

### Phase 7 — private operator staging

See [private live connectivity](docs/live-stage.md) for the isolated local
dashboard, authorized-source prerequisites and real-data validation gates.

### Phase 8 — synthetic reliability and recovery

See [live reliability](docs/live-reliability.md) for the accelerated load
harness, wall-clock interactive soak, CI evidence, health diagnostics and
local troubleshooting. No active real F1 feed has been verified.

### Phase 9 — authorized live-source sample validation

See [provider validation](docs/provider-validation.md) for an offline synthetic
self-test, private manifest preparation and the explicit authorized operator
sample workflow. Passing synthetic/CI checks does not verify an active F1 feed.

### Phase 11 — Production readiness

For bounded historical startup, loopback monitoring, private-stage coverage,
database TLS/recovery and the local/deployment acceptance checklist, see
[production readiness and operating runbook](docs/production-readiness.md).
The public historical app remains separate from private provider staging.

### Phase 12 — External validation and release evidence

See [private release validation](docs/release-validation.md) for revision-bound
provider, 24-hour host observation and release review tooling. Actual
external evidence and independent review are still required; synthetic tests
cannot approve production live telemetry or release activation.

### Phase 13 — Private historical telemetry replay

See [historical replay guide](docs/historical-replay.md) for the local,
completed-session archive workflow, explicit authorization and dashboard.
Playback preserves source time and never claims to be real-time data.

### Phase 14 — Private historical replay review

See [historical replay review](docs/historical-replay-review.md) for the bounded
historical collector, coverage and analytics cross-check, real local WebSocket
benchmark and private acceptance workflow. A passed review is not production
live-provider approval.

### Historical session coverage

See [multi-session coverage](docs/historical-session-coverage.md) for bounded
distinct-circuit review and ordered virtual-clock processing of private archives.

### Processed historical source qualification

See [TracingInsights source qualification](docs/tracinginsights-qualification.md)
for the private read-only processed-lap JSON diagnostic. Processed traces
are distinct from independent raw session observations and must be identified
as such. P21.2 adds an isolated private [processed lap-trace importer and
comparison page](docs/processed-lap-traces.md); the ordinary distance-based
explorer and raw replay contracts are unchanged.

## Current development priorities

1. Historical ingestion: validate source schema, identity, units, coverage and
   authorized imports across sessions; keep original source data private.
2. Real-time telemetry: qualify an authorized active provider and validate
   normalization, receipt/source timestamps, reconnection and gap handling.
3. WebSocket streaming: connect validated observations to bounded, resumable
   dashboards; verify real-session reliability and hosting before public use.

The experimental machine-learning implementation has been removed from this
branch. No prediction routes, model artifacts or training tasks are shipped.

### Private processed weekend history

The separate [weekend history guide](docs/processed-weekend-history.md)
documents paired lap/weather CSV validation, atomic private local import and
the dashboard at /weekend.html. It retains missing timing and source flags
without claiming high-frequency telemetry. No dataset is bundled with this
feature.

### P20.1 — offline compressed telemetry source

See the [offline adapter guide](docs/signalr-offline-adapter.md) to switch
between the existing synthetic source and fictional compressed SignalR-shaped
messages without changing the WebSocket protocol or dashboard. No provider
connection is included in that offline mode. The separate
[optional private live SignalR transport](docs/local-live-signalr.md) is
disabled by default and uses the same decoder, with separately authorized
local recording available.

### Liquid-glass workspace and optional private car studio

The refreshed workspace uses frosted panels and an optional fixed, supplied
RB22 model on the historical, live and separate private operator dashboards.
See the [local setup and private model guide](docs/liquid-glass-ui.md). The
actual branded model is not committed or bundled with an image; install your
authorized local copy and use the private Compose override to show it.

### Workspace overview

Open http://localhost:8000/overview.html for the shared workspace navigation
and local API, database, imported-history and synthetic-stream status. The
overview never starts a provider connection or a replay, and existing page
URLs are unchanged.

### P24 — Carbon pit-wall dashboard

All five workspace pages use the shared local theme, accessible keyboard
navigation, and the existing telemetry/control logic. See the
[pit-wall UI guide](docs/pitwall-ui.md) for scope and testing. The historical and live-replay pages add a central unbranded 3D car,
recorded-sample or live-observation HUD, and session-aware illustrative team colours.
Three.js is pinned and served locally; no CDN or licensed model is required.

### P25–P28 — Telemetry-first release checkpoints

See [offline release readiness](docs/offline-release-readiness.md) for
private historical import-to-dashboard checks, fictional provider parity,
multi-viewer WebSocket recovery and the full local acceptance workflow.
Real-time provider authorization and deployed-host validation remain
external release gates. ML stays deferred until authorized training data
is available; the public deployment settings and existing UI are unchanged.
