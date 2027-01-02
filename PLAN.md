# Laplytics — telemetry-first roadmap

Historical timing and telemetry are the foundation of Laplytics. Complete
each gate before expanding the next area. Earlier research plans remain in
Git history and are superseded by this roadmap.

## 1. Historical telemetry

- Validate authorized data sources and keep original files outside Git.
- Define a source-aware import contract: season, circuit, meeting, session,
  driver, lap, units, timestamps, missing channels and provenance.
- Keep timing-only data, processed lap traces and independently observed
  full-session car/location archives distinct. Never invent missing channels.
- Build repeatable import and coverage reports, verify duplicates and
  identity crosswalks, and compare representative recorded laps in the explorer.
- Verify ingestion, storage, querying, display, export and repeat imports
  on multiple completed sessions.

Acceptance: authorized real historical examples are reproducible from inputs
to dashboard, with explicit coverage, source classification and limitations.

## 2. Real-time telemetry ingestion

- Qualify a permitted active provider; verify field contracts, session scope,
  source and receipt timestamps, ordering and packet quality.
- Exercise authentication, bounded buffering, retry and invalid-data handling.
- Declare outages and missing readings rather than showing stale data as current.
- Validate sustained active-session performance and compatible persistence
  only where retention is authorized.

Acceptance: genuine authorized live session evidence, measured throughput and
latency, recovery and quality reports; offline replay is not live-feed evidence.

## 3. WebSocket streaming and reliability

- Connect validated observations to the existing bounded streaming contracts.
- Verify snapshots, sequence/cursor recovery, backpressure, heartbeats, shared
  state, multi-client access and dashboard rendering.
- Exercise disconnects, slow clients, schema mismatches, and wall-clock soak.
- Independently review source rights, deployment health, security and rollback.

Acceptance: a real authorized session demonstrably streams to the dashboard
with accurate current/stale status and stable host/client resource use.

## Working process

Use feature branches and reviewable pull requests. Keep production historical
and read-only until the live gates are verified. Do not publish private data,
tokens, authorization records or unverified real-world claims. See the README
for current commands and runbooks.

## P25–P28 implementation checkpoints

- P25: private batch round-trip and browser acceptance; expand coverage only
  with more authorized data. No public data import.
- P26: offline adapter parity and replay validation; genuine live-provider
  authorization and active-session evidence remain open.
- P27: offline loopback streaming and accelerated load recovery; production
  host and real-session evidence remain open.
- P28: deferred ML integration in a separate future PR, after authorized
  training and untouched evaluation session data are available.

See [offline release readiness](docs/offline-release-readiness.md) for
commands and the distinction between offline and production acceptance.
