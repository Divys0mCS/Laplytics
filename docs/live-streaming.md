# Phase 3: fixture WebSocket streaming

The historical REST explorer remains the default. No provider connection or
production stream is enabled. This phase is a single-process synthetic fixture
demonstration, not an authorized live F1 service. P2.9 remains the prerequisite.

## Local acceptance

From the repository root, set the existing local Docker secrets in `.env`.
Set `ENABLE_LIVE_FIXTURE=true` in that file and run:

```sh
docker compose -p racepulse-historical up --build -d
```

Historical explorer: http://localhost:8000. Fixture diagnostics:
http://localhost:8000/api/v1/live/health. The diagnostics request does not start
the producer. Open the historical explorer and run this in browser DevTools:

```js
const ws = new WebSocket("ws://localhost:8000/api/v1/live/sessions/1/ws");
ws.onmessage = (event) => console.log(JSON.parse(event.data));
ws.onclose = (event) => console.log("closed", event.code);
```

The 4-second synthetic session delivers seven raw records, six distinct
observations; the duplicate is suppressed. The first client starts one shared
producer. Clients see a snapshot, status transitions and updates, then a
completed status and normal close. Later clients see the completed snapshot.
To restart the demonstration, restart the backend container; this generates a
new stream epoch. Disable the flag after testing. No fixture writes go to Neon.

## Protocol v1

WebSocket endpoint: `/api/v1/live/sessions/1/ws`. Session 1 is exclusively
the bundled fixture; it is NOT local historical session ID 1. Exact allowed
Origin headers are required. The default is loopback on port 8000; production
is hard-disabled regardless of the flag. CORS alone cannot secure WebSockets.
The socket is read-only; client application messages close it.

Optional query parameters:
- `drivers=11,22` (empty means all)
- `topics=car_data,location` (empty means all)
- `epoch=<UUID>&after=<sequence>` (both required for resume)

Each frame carries protocol version, source, session key, source mode and
cursor (epoch and sequence). Sequence starts at zero, increments for each
accepted unique arrival in this epoch, and remains global across filtered
subscriptions. Missing sequence values in a filtered stream are expected.
Consumers must never interpret a filtered sequence jump as a lost message.

| Message | Client action |
| --- | --- |
| snapshot | Replace selected latest topic state; commit its cursor. |
| observation | Apply only if observation time is newer for that driver/topic; commit cursor. |
| resume | Retain existing state; high-water cursor is not acknowledged yet. |
| status | Report lifecycle; on resume bootstrap, commit cursor after all preceding replay frames. |
| heartbeat | Show connection liveness; do not advance acknowledged cursor. |

On resume, replayed matching observations are followed by a status checkpoint
at the bootstrap high-water mark. Live updates follow the checkpoint. Use a
cursor only together with the corresponding client state and identical filters.
If filters change or local state is lost, omit the cursor to request a snapshot.
Stale, future, or wrong-epoch cursors also receive a replacement snapshot.
Parse timestamps as instants (ISO strings may contain different fractional precision).
Each topic sample is independently timed, not a partial patch, and null data
does not mean zero. Late arrivals are delivered but cannot regress latest state.
Raw position coordinates are provider-scoped, not track-aligned or metric.
No lap, gap, tire or sector values are inferred by this contract.

## Bounds and failure handling

- 32 active sockets, 128 queued frames per subscriber, 1024 retained observations,
  max 200 latest driver/topic slots per manifest; bounded reconnect history.
- Slow subscribers get disconnected independently (1013); send deadline 5 sec;
  10-sec heartbeat during inactivity. Completed sessions close 1000, failed
  sessions 1011, unexpected client commands 1008.
- Docker local Uvicorn inbound frame limit is 4096 bytes, queue size 1.
  Other launch methods should use the same flags. The query string is capped
  at 2048 bytes; no wildcard origins or browser credentials are used.
- Duplicate/correction suppression covers retained observations and latest
  state; beyond the bounded window an old record may be delivered again.
  The client uses observation time and epoch to avoid regressing its state.
  Persistent provider deduplication remains the separate Phase 2 database sink.
- Memory and sequence are per process, lost on restart. No multi-worker or
  cross-instance fanout; a future shared broker/retention layer is required.
- Diagnostic last-publish age is elapsed monotonic time, not upstream latency.
  The fixture timestamps are historical synthetic timestamps, so subtracting
  them from wall clock would not measure transport latency.

## Verification and next gate

Unit and loopback tests cover contract validation, source/display policy,
deduplication, late arrivals, bounded history, snapshot replacement, filtered
resume, concurrent clients, slow client isolation, cancellation, admission,
and production disabled state. The local loopback acceptance test opens 16
clients over real WebSockets; the broker stress test delivers 2048 distinct
observations to 31 fast subscribers with one intentionally stalled subscriber.
Neither is a production throughput or capacity benchmark.

Phase 4 may consume this versioned stream and add the dashboard, track map,
timing/analytics contracts and source status. A real provider needs documented
access, retention and redistribution rights plus isolated race-weekend
validation before deployment. Never label a synthetic/replay source as live F1.
