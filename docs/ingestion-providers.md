# P22 — Pluggable private ingestion providers

The private historical replay and ingestion workers share the existing
`StageState` consumer, readiness checks, snapshot schema and loopback-only
stage WebSocket. There is no separate public broadcaster. The provider
interface (`TelemetryProvider.frames()`) emits normalized in-process
`LiveObservation`, position or lap report envelopes scoped to exactly one
manifest. Invalid frames are explicitly counted by the existing lifecycle.
P21.2 processed lap JSON has a different time-domain contract; live
observations are deliberately not stored as processed historical arrays.

## Offline commands (no credentials or upstream connections)

From `backend`, set the single source switch and run the local viewer:

```powershell
$env:INGESTION_MODE = "openf1"
python -m scripts.run_ingestion_stage --fixture
# Stop the stage before changing mode.
$env:INGESTION_MODE = "authorized_live"
python -m scripts.run_ingestion_stage --fixture
```

Open http://127.0.0.1:8765/. Both exercises use the existing fictional
manifest, even when using the compressed SignalR-shaped decoder. The fixture
does not prove provider interoperability; the OpenF1 WSS handshake is
separately exercised using a fake MQTT client. The SignalR implementation
decompresses Base64/raw-DEFLATE or zlib `CarData.z` and `Position.z` records
using the existing bounded decoder, rejects malformed or out-of-scope
messages and does not invent lap or ordering reports. Direct SignalR
network access is disabled by default. The separate [optional local live
transport](local-live-signalr.md) requires explicit private authorization,
an active manifest, a provider bearer and `ENABLE_LOCAL_LIVE_SIGNALR=true`.
Actual recorded authorized SignalR examples have not been supplied.

## Historical replay

```powershell
$env:INGESTION_MODE = "replay"
python -m scripts.run_ingestion_stage --manifest data/private/session/manifest.json --car-data data/private/session/car.json --location data/private/session/location.json --confirm-private-authorization
```

Replay mode (the default) delegates to the existing private replay CLI,
including multi-chunk options when P21.4 is merged. It preserves source
timestamps and uses local receipt times, not original network delivery times.

## OpenF1 authorization boundary

The official [OpenF1 authentication guide](https://openf1.org/auth.html)
documents MQTT over TLS WebSockets at
`wss://mqtt.openf1.org:8084/mqtt`, with an OAuth2 access token as MQTT
password. P22 adds that transport option using the existing Paho MQTT
client, TLS verification, specific subscribed topics and acknowledgement
checks. The old TLS TCP transport remains compatible. The new runner
requires an explicit active manifest, `--confirm-private-authorization`,
an approval reference and either a valid static access token or both
`OPENF1_USERNAME` and `OPENF1_PASSWORD` before creating a real OpenF1 adapter.
Export secrets in the operator's private shell/secret store; do not commit
them, paste them into logs, or expose them to a browser. Credentials take
precedence when both are supplied. If both are absent, `OPENF1_ACCESS_TOKEN`
retains the original static-token behavior; partial credentials are rejected.
A failed credential exchange never silently falls back to the static token.

The authenticated transport requests a token from the documented first-party
HTTPS token endpoint only after passing the existing approved-active-manifest
gate. It validates the bearer response and expiry, caches the token in memory,
and re-exchanges the same authorized credentials ahead of expiration (up to
60 seconds early). OpenF1 documents username/password re-exchange, not a
separate refresh-token or client-credentials grant. Temporary token endpoint
failures retry with bounded backoff while the old token is valid; credential
rejection is terminal. MQTT authenticates at CONNECT, so a successful
rotation deliberately reconnects with the renewed token. The shared stage
clears current observations and records a discontinuity, with a separate
bounded credential-rotation counter rather than consuming the network retry
budget. Shutdown cancels outstanding refresh tasks. Tokens, credentials and
raw response bodies are never included in diagnostics.

Actual credential exchange, token rotation at a real provider, and
operational testing still require authorized access; all verification here
uses mock HTTPS and MQTT clients.
Permission to consume data privately does not authorize redistribution or
production live deployment. No paid account or provider connection was made
during implementation or tests.

## Reliability

The transport's callback queue and normalized frame FIFO have bounded
capacity (default 512, max 2,048 each). Overflow produces an explicit
source discontinuity rather than silent dropping/overwriting. Intermediate
queued observations are discarded on interruption; the shared stage lifecycle
clears current observations, reconnects with exponential backoff (1, 2, 4
seconds by default) and enforces its retry and session-duration budgets.
MQTT protocol keepalive and delivery-idle limits are independent; the
normalized layer checks delivery inactivity, not synthetic provider heartbeats.
Rejecting authentication/protocol errors is terminal. Reconnecting does not
backfill missing packets. The private health/snapshot diagnostics expose
bounded queue counts, overflow, idle timeouts and transport counts.
Neither the public WebSocket contract nor the production historical API is
changed; no ML has been added. Optional SignalR capture is isolated from the
existing fixture and OpenF1 paths and requires separate retention approval.
