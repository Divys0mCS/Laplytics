# Phase 2 — Live ingestion (KAN-5)

## P2.1 / KAN-10: provider decision (2026-12-31)

- OpenF1 [documentation](https://openf1.org/docs/) distinguishes free historical
  and subscription-backed real-time data. [Authentication and MQTT/WSS](https://openf1.org/auth.html)
  are documented. [Provider usage](https://openf1.org/) distinguishes personal
  educational access from other licensing needs. No subscription, credentials,
  data retention permission or public redistribution permission has been verified.
- Build and test using original synthetic fixtures first. Replay of real records
  needs approved access and retention/display where applicable. The historical
  ENABLE_PUBLIC_OPENF1 flag never authorizes the live path.
- Provider-neutral ingress and isolated persistence; no live network call or
  automatic background ingestion in deployed FastAPI. A real provider adapter
  must fail closed until access and use are documented, use backend-only secrets,
  respect provider budgets, use encrypted transport, and be tested privately.
- The existing case study (Silverstone) and historical REST routes remain unchanged.

Open questions before a real-provider run: subscription and terms evidence,
allowed audiences, storage/retention, provider credentials, retry/rate policy,
source timestamp/position units and a supported session to validate. The test
fixture implementation does not represent real F1 data.

## P2.2: provider-scoped observation contract

`app.live.contracts.LiveObservation` (version 1) separates provider session
keys and car numbers from internal RacePulse IDs. UTC observation and receipt
times are separate; source, session, driver, topic and observation timestamp
form a stable record ID. Car and location events retain their own timestamps.
Missing channels remain null; binary brake state is not analog brake pressure.
Coordinates remain provider-frame raw units until a calibrated mapping exists.
Historical `app.schemas.canonical_telemetry.TelemetrySample` stays unchanged;
conversion into it will require explicit identity reconciliation and validated
alignment. Conflicting corrections to a source record must be reported, not
silently overwrite evidence.

## P2.3: discovery

Discovery consumes session and driver metadata snapshots using explicit provider
keys or a uniquely active UTC window. Ambiguous windows and conflicting car
identities fail closed. Fixture discovery is independent of network access;
a future approved provider transport can supply the same snapshots. No driver
name or car number is treated as a historical database ID.

## P2.4: ingestion lifecycle

The async `LiveSource` and `ObservationSink` interfaces are transport-agnostic.
One pending read, bounded batches and timed flushes keep the pipeline bounded;
invalid events are counted and isolated, sink failures propagate. Session and
driver scope is checked before accepting a normalized observation. Access
policy is enforced before opening a source. The historical API never starts
this worker automatically.

## P2.5: validation and deduplication

Normalize `car_data` and `location` separately; reject non-finite numbers,
invalid gear/brake/control values, invalid timestamps and mismatched identities.
Car and position samples can arrive out of order and retain their original UTC
observation times. The bounded nonpersistent sink classifies repeated evidence
as duplicates and conflicting observations as conflicts, preserving the first
record. It fails rather than evicting identity history. Persistent idempotency
is handled by the database in P2.6.

## P2.6: persistence

Migration `71b9f07d2e31` adds only `live_sessions` and `live_observations`.
The source/session manifest is scoped by its provider keys; indexed timestamp
queries support future WebSocket backfill. A transaction inserts the manifest
and normalized batch using database uniqueness, reports duplicates and
conflicting corrections, and preserves the first evidence. PostgreSQL is the
production dialect; SQLite is only used for isolated unit tests. Do not run
this migration against Neon until staging/backup review. Downgrade would drop
live evidence; export it before rollback. Historical lap and trace tables are
not altered; reconciliation into completed historical laps is future work.

## P2.7: replay source

`backend/data/live/synthetic_session.json` contains original fabricated test
observations (two fictitious drivers, seven deliveries including a duplicate).
`ReplaySource` orders by source time and schedules relative to monotonic time;
`speed=0` runs immediately, `speed=1` preserves recorded timing. Limits bound
file and event count. The synthetic mode only accepts the bundled fixture;
external real-record replay requires explicit documented source permission.
The recorded session does not appear in the historical explorer without an
explicit, validated identity reconciliation step.

## P2.8: recovery and observability

`run_with_recovery` reports state, attempts, bounded reconnect count, elapsed
time and exact ingestion counters (received, invalid, inserted, duplicates,
conflicts, batches). Retry is limited to adapter-declared transient source
failures; configuration and database errors remain visible. Buffered validated
observations flush on a source disconnect. An idempotent sink permits repeat
replay without duplicate storage. A real provider adapter must implement its
own authorized backfill/watermark strategy before continuous live readiness;
no claim of missed-packet recovery on an untested broker is made.

## P2.9: verification and release gates

Run from `backend/` in the existing environment:

```sh
python -m scripts.run_live_fixture --speed 0 --repeat 2
python -m pytest tests/unit -q
node --test tests/frontend/*.test.mjs
```

Expected first fixture run: 7 received, 6 inserts, 1 duplicate, 0 invalid and
0 conflicts. Second: 7 received, 0 inserts, 7 duplicates. Results are JSON
and identify the source as synthetic. `--speed 1` replays at original timing.
No network connection or persistent DB is used by default.

For an isolated local PostgreSQL test database only, set the test environment
and database URLs per `docs/development.md`, apply `alembic upgrade head`,
then use `--persist-fixture` (never on the hosted historical database).
The CI integration harness tests the additive migration and idempotence.
This phase does not enable a provider connector, WebSocket endpoint, public
live display or historical conversion of live sessions. Authorized real source
validation and staging checks are required before production.
