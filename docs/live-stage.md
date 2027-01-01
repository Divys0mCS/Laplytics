# Phase 7 — Private live connectivity and staging

## Release scope

Phase 7 is a private operator stage, not a public live feed. It is separate from
the deployed historical app and the Phase 4/5 synthetic dashboard. The public
FastAPI app never mounts the private stage endpoints. No provider subscription,
real credentials, live timing session or rights to publicly redistribute data
have been verified. No real provider network requests or real-model predictions
were made during development. All acceptance uses original synthetic data.

The official OpenF1 [authentication guide](https://openf1.org/auth.html)
documents MQTT TLS at port 8883, bearer-token access and JSON objects
corresponding to REST endpoint fields. The [API documentation](https://openf1.org/docs/)
describes paid real-time access and historical access. Do not circumvent
authentication or assume that a subscription grants data retention, model
training or public redistribution rights. The FastF1 library's recording
features are not proven to supply an authorized, complete public real-time feed.
This adapter is OpenF1-specific; a later authorized source may implement the
same packet interface. No subscription is purchased or required for the demo.

## Run local synthetic demonstration (no provider or database)

From the repository root on Windows:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m scripts.run_live_stage --mode fixture
```

Open http://127.0.0.1:8765/ immediately. A 36-second original circuit fixture
generates provider-shaped car, location, position and lap reports at recorded
intervals. In the UI, select a driver and reference, view live traces, reported
positions, lap/sector durations and measured pace metrics. On completion the
viewer freezes its final snapshot. Restart the command for a new demonstration.

## Authorized private operator stage

Use this path **only** after verifying authorization for live access and private
processing. Install the separate optional client dependency:

```powershell
python -m pip install -r requirements-live.txt
```

Supply an actual current, approved session manifest outside the repository
(or in ignored data/private). It must follow SessionManifest fields:
session.source = openf1:live-v1, session_key, meeting_key, name, starts_at,
ends_at (timezone-aware), drivers (driver_number, name, optional code).
Use the real provider IDs and actual active session window; do not guess them.
The manifest can be created from authorized metadata snapshots using
app.live.discovery.discover_session. The operator must privately set
OPENF1_ACCESS_TOKEN to an authorized current token and
LAPLYTICS_LIVE_APPROVAL_REFERENCE to a nonsecret approval reference. Do not put
tokens in commands, code, browser, Git, reports, images, or public deployment
configuration. Run:

```powershell
python -m scripts.run_live_stage --mode provider --manifest data/private/current-session.json --confirm-private-authorization
```

The CLI fails closed without the affirmative confirmation, approval reference,
token, exact provider namespace and active session. Authentication failure
stops the run; obtain a fresh authorized token and restart rather than
bypassing the provider. No token acquisition or refresh is automated. MQTT
subscribes only to car_data, location, laps and position; the broker packet
shape is based on documented JSON objects, not untested delta decoding.
Connection and subscription confirmation, certificate verification, bounded
queues, idle timeouts, retries and task cleanup are implemented. Reconnect
does NOT promise backfill. The state and chart history clear on each source
gap, and the gap counter makes loss explicit. Provider corrections that conflict
with existing evidence are counted and not silently merged.

## Interpretation

- Car channels and raw coordinates preserve independent source timestamps;
  receipt timestamps are recorded separately. Raw location points are not an
  asserted circuit map, distance, metre conversion, or interpolated movement.
- The pose/position grid uses supplied position reports; no gap calculation.
  Lap duration and sectors are directly reported values and may be missing.
  OpenF1 lap start is approximate. No actual lap completion time or clean-lap
  status is synthesized. Partial same-lap reports fill missing fields only.
- Metrics are measured-sample averages, maxima, and brake-active sample
  percentage in a 15-second source-time window, not time-weighted telemetry.
  Speed comparison requires current reports with source skew <=500 ms.
- Current car and location/position displays expire after five seconds of
  receipt age (provider source time also must be within ten seconds). Retained
  charts represent prior observations; unavailable current readings are blank.
- No real ML inference is enabled. Reported lap durations plus approximate
  start/pit-out flag alone are insufficient for Phase 6's actual completion,
  availability and full clean-lap evidence contract.

## Local hosting and operation

The separate application binds 127.0.0.1, checks the actual loopback peer,
expected Host and same-origin WebSocket requests, allows four viewers, never
accepts WebSocket commands and uses no-store responses. It does not use reverse
proxy headers, expose a production endpoint, write provider reports to disk/DB,
or mount the stage on main. Do not expose it via a tunnel, port-forward,
reverse proxy or on a shared untrusted machine. Loopback isolation is not
multi-user authentication; other local processes can access the stage.
Run one producer per operator process. Stop with Ctrl+C. Hard runtime limit is
six hours or the declared provider session end, whichever comes first; use --max-seconds for a shorter run. A fixed token can expire;
authentication/permission failures stop rather than loop.

## Remaining deployment gate

Before using a real provider, confirm source access, allowed audiences and
retention/training permission. Test MQTT handshake and sample shape during an
approved active session, inspect actual latency, packet loss and field
semantics. Independently evaluate real historical model data as documented in
historical-pace-validation.md. Test sustained session hosting, staged
operational alerts, schema and provider budget, and rollback. Render free web
service idle behavior and a sleeping Android tablet are not validated
always-on ingestion hosts. Do not expose production live data or predictions
until these checks pass. Local fixture and fake MQTT tests demonstrate the
software path, not genuine feed availability.
