# Phase 11 — Production readiness and operating runbook

This milestone improves deployability and local monitoring. It does not
activate live provider data or production ML and does not grant rights to
store or redistribute them. The historical public app and private live stage
remain separate processes. CI never connects to an actual provider.

## Topology

```mermaid
flowchart TD
    Browser[Historical browser] --> Ingress[Trusted HTTPS ingress]
    Ingress --> API[Single historical API process]
    API --> DB[(Authorized PostgreSQL)]
    LocalMonitor[Loopback health monitor] --> API
    Provider[Authorized current provider] --> Stage[Private local live stage]
    Stage --> LocalViewer[Local operator viewer]
    LocalMonitor --> Stage
    Stage -. Independent validation only .-> Evidence[Private evidence review]
    Evidence -. Not automatically enabled .-> ML[Production ML disabled]
```

Ingress applies its own request limits and HTTPS. The default launcher does
not trust forwarded headers. Never proxy or publish the private stage.
The local monitor is read-only and does not keep a service awake, restart a
service, send notifications, or upload diagnostics. It checks a fixed
loopback endpoint only; run on the service host or within its container.

## Local historical startup (Windows PowerShell)

After all Phase 11 PRs are merged:

```powershell
cd C:\Users\hp\Laplytics
git checkout main
git pull origin main
docker compose -p racepulse-historical up --build -d
docker compose -p racepulse-historical ps
docker compose -p racepulse-historical exec backend python -m scripts.monitor_service --samples 12 --interval 5
```

Keep the existing `.env` and database volume. Generating a different
PostgreSQL password in `.env` does not change a previously created database's
password. Do not delete the volume to fix a startup failure. For a new setup,
generate independent secrets as in the README; Windows PowerShell 5.1 can use
.NET's cryptographic random generator where local Python is unavailable.
Visit http://127.0.0.1:8000/ and confirm a historical comparison loads.
Without an approved upstream source use only explicitly synthetic demos.

`/health` checks process liveness; `/health/ready` checks database access.
Neither tests external provider health. Both are uncached. The monitor
requires both, reports only status, coarse reason, sample index, wall
timestamp and request duration, and emits one alert transition after three
consecutive unhealthy samples (configurable 1–10) and one recovery transition.
Its duration is local probe time, not provider latency. It returns exit 3 if
the final sample is unhealthy, even if the alert threshold was not reached.
The finite monitor supports 1–3600 samples at 2–60 second intervals;
network operations also have per-operation socket timeouts. It is not an
always-on monitoring daemon or alert destination.

## Private live stage health

Run from the backend host Python environment, separately from the historical
container. Use Phase 7 instructions for installing dependencies. For a
longer free synthetic check:

```powershell
python -m scripts.run_live_stage --mode soak --soak-seconds 90 --soak-drivers 20 --soak-hz 4 --gap-at 30 --gap-at 60
```

Open http://127.0.0.1:8765/ and, in another shell from the same backend:

```powershell
python -m scripts.monitor_service --service stage --samples 20 --interval 5
```

`/api/stage/health` distinguishes stage status and receipt activity from
`operational` readiness. `/api/stage/ready` returns 200 only when the stage is
streaming and at least 80% (rounded up) of declared drivers have fresh accepted
car and location observations with speed, throttle, brake, gear and RPM.
For provider data, receipt age must be 0–5 seconds and source observation
age 0–10 seconds; future timestamps, gaps, duplicates of old observations and
incomplete channels cannot establish readiness. Synthetic mode checks receipt
age only because source times are fictional. Finished/failed/retrying stages
are never ready, even if retained charts are visible. A 503 near a deliberate
gap or at the end of the synthetic run is expected. The private UI reflects
coverage and never treats it as public activation, verified source rights or
real-model approval.

## Deployment checklist

- Private staging database and authorized historical corpus, isolated from
  production and tests. Back up actual data and practice restore before changes.
- Set the production environment, separate random key, explicit safe CORS
  origins and verified-TLS PostgreSQL URL; no debug, fixture or reset flags.
  Run the configuration-only preflight as described in [public release](public-release.md).
- Apply migrations once after backup; deploy the tested image revision using
  the one-worker launcher. Keep the stage separate. The default image still
  applies migrations on startup for compatibility; configure a one-time
  migration step and explicit launcher for a controlled production rollout.
- From a trusted network verify the HTTPS historical dashboard, liveness,
  readiness, read-only policy, limits, and denied live-fixture endpoints.
  Measure real database latency after certificate verification and tune budgets
  only with evidence. Use provider authorization before any real data call.
- Observe health for the entire required uptime interval, including process
  restart, network outage, power/reboot and recovery. A short local fixture or
  CI test is not 24/7 hosting evidence. Free/sleeping or mobile hosts need an
  independently verified lifecycle and network test.
- Configure operator notifications and ingress limits on the actual host;
  no automatic provider retry beyond the existing bounded stage policy.
- Rollback the image to the last known-good revision after checking migration
  compatibility; avoid destructive migrations/reset against actual data.
  Retain private evidence per the approved retention policy; never publish
  raw frames, tokens, approval references or learned weights.

## CI acceptance

The new Compose job runs on a disposable project with generated secrets and
a fresh volume. It tests non-root container startup, migrations, read-only
HTTP, disabled fixture, production configuration preflight, separate liveness
during a deliberately interrupted database, readiness 503, monitor failure,
database recovery, and backend restart. The CI-only cleanup deletes its own
isolated volumes. Do not run the destructive smoke script on your PC or
reuse its project name; the non-destructive operator commands above are
the appropriate local checks. The actual production DB/provider/host remain
unverified. A green synthetic or CI result is not authorization to activate
production live telemetry or ML.
