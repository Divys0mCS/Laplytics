# Offline compressed telemetry adapter (P20.1)

This development-only source tests the compressed-message boundary using
fictional telemetry. It does not access Formula 1, authenticate to a service,
record provider traffic or enable public live telemetry.

## Architecture

The existing synthetic source supplies car, position and timing observations
at its normal pace. The new source adapter encodes only the car and position
observations as synthetic `CarData.z` and `Position.z` messages, then decodes
them into the existing `RawEvent` schema. The existing normalization,
ingestion task, broadcast sink, broker, WebSocket server and dashboard consume
these events without a protocol or frontend change. Timing observations pass
through from the original fixture; the compressed car and position messages
do not fabricate lap timing or merge independent timestamps.

The decoder is independent of the source wrapper and accepts a compressed
message, its receipt timestamp, and a declared session manifest. It supports
strict Base64 and one complete raw-DEFLATE or zlib stream; it rejects
malformed JSON, out-of-scope channels/drivers/timestamps, trailing data and
oversized messages (256 KiB compressed, 2 MiB decoded, up to 2,048
observations per message). Missing optional measurements remain absent.
Source timestamps and receipt timestamps remain distinct. Each message is
validated in full before observations are emitted.

## Local testing

In the existing local `.env`, set:

```dotenv
ENABLE_LIVE_FIXTURE=true
LIVE_INGESTION_SOURCE=signalr_fixture
```

Keep all existing database and development settings. From the repository root:

```sh
docker compose -p racepulse-historical up --build -d
```

Open http://localhost:8000/live.html and use the existing synthetic fixture
dashboard. The original fixture namespace and labels are retained because all
measurements are fictional. To switch back, set
`LIVE_INGESTION_SOURCE=fixture` and restart the service with the same Compose
command. The default is unchanged; the alternate source is rejected in
production, and it cannot enable the dashboard by itself.

The automated acceptance tests exercise both sources through the same
WebSocket route, including concurrent clients and resume behavior. The CI
browser checks run the unchanged dashboard against both modes.

## Scope and next gate

The separate [private live transport](local-live-signalr.md) is now available
as an explicit opt-in; it does not change this offline path.

This is an in-process offline source adapter, not a connected upstream
worker or separate process. No external client dependency, network transport,
provider credentials or live endpoint is included. Actual provider integration
requires explicit authorization for programmatic access and intended
processing/display, an approved source contract, and independent validation.
A real provider must use honest provider provenance and the applicable
private-stage or public-release gates, never be labelled as a fictional
fixture. If a separate process is later needed, it must publish through an
explicit IPC/queue boundary rather than assuming an in-memory broker can be
shared across processes.
