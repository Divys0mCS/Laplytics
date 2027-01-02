# Optional private live SignalR transport

The original offline packet decoder (`app/live/signalr_adapter.py`) and
fictional fixture generator and tests are unchanged. The separate private
ingestion runner can now opt in to an authenticated **SignalR Core JSON
WebSocket** connection. It unwraps only `CarData.z` and `Position.z` into
`SignalREnvelope` objects, preserving local UTC receipt times and leaving
the measurement timestamps and validation to the original decoder. It then
uses the existing all-or-nothing normalization, bounded ingestion buffer,
stage state and private WebSocket viewer.

The public API, public fixture runtime and production mode do not start this
transport. The default, including a missing flag, is **off**. FastF1's current
live client is a synchronous recording client; this implementation instead
uses the existing `httpx` and `websockets` dependencies. It implements the
Core negotiation, JSON handshake, `Subscribe` completion, `feed` invocations
and keepalives for the endpoint used by
[FastF1's live client](https://github.com/theOehrly/Fast-F1/blob/main/fastf1/livetiming/client.py)
and the [SignalR Core protocol](https://github.com/dotnet/aspnetcore/tree/main/src/SignalR/docs/specs).
No new package is required.

## Authorization and operator setup

Before running, confirm that your provider permits programmatic live access
and your intended private processing/display. An AWS login, race-streaming
subscription, or possession of a token alone does not establish this
permission. Use a provider-approved, already-issued valid bearer token, not
an OpenF1 or AWS token. This runner does not obtain, refresh or bypass
provider credentials. An authentication rejection is terminal; stop and use
an approved renewal process before restarting. There is no unauthenticated
fallback, public broadcast or automatic discovery.

Create a current, authorized manifest at
`backend/data/private/signalr/manifest.json`. Use real operator-verified
session/meeting identifiers, UTC start/end, and all participating driver
numbers. The following is a **schema example only**, not valid current
session metadata or actual driver identities:

```json
{
  "session": {
    "source": "signalr:live-v1",
    "session_key": 123,
    "meeting_key": 12,
    "name": "Example race session",
    "starts_at": "2027-01-01T12:00:00Z",
    "ends_at": "2027-01-01T15:00:00Z"
  },
  "drivers": [
    {"driver_number": 11, "name": "Example driver", "code": "EXA"}
  ]
}
```

Replace all example metadata with your approved active session values.
The compressed feed does not provide the existing canonical session IDs;
the explicit manifest is the operator's scope, not an independently verified
provider session identity.

From the repository root, in PowerShell:

```powershell
cd backend
python -m pip install -r requirements.txt
$env:INGESTION_MODE = "authorized_live"
$env:ENABLE_LOCAL_LIVE_SIGNALR = "true"
$env:LAPLYTICS_SIGNALR_APPROVAL_REFERENCE = "<your documented approval reference>"
# Inject SIGNALR_ACCESS_TOKEN using your local secret store or private shell.
python -m scripts.run_ingestion_stage --manifest data/private/signalr/manifest.json --confirm-private-authorization
```

The runner requires all four: the feature flag, explicit active SignalR
manifest, approval reference and confirmation flag, plus a nonempty bearer.
It does not start the viewer on a rejected configuration. Open
http://127.0.0.1:8765/ on the machine running the stage, and use
`/api/stage/health` or `/api/stage/ready` to inspect aggregate status.
The default maximum runtime is six hours, bounded by the manifest's end time;
`--max-seconds` can shorten it. Ctrl+C stops the stage. Set the flag back to
`false` to disable real connections on subsequent runs. The existing
`--fixture` command remains offline even when the flag is on.

On a privately administered EC2 host, export the same variables in your
private shell (or inject them via a secret store) and run the same Python
module from `backend`. Keep the existing loopback binding and do not open
port 8765 in the security group or use a public reverse proxy. Access the
viewer through an authenticated private SSH tunnel, for example
`ssh -L 8765:127.0.0.1:8765 <user>@<authorized-host>`
from your own computer, then open the same loopback URL.
The tunnel authenticates viewer access to the host, not access to the data
provider. Keep the host and credentials private.

## Optional offline captures

Only if retention is separately permitted, add both flags to the live command:

```powershell
python -m scripts.run_ingestion_stage --manifest data/private/signalr/manifest.json --confirm-private-authorization --record-signalr --confirm-signalr-recording-authorization
```

Each connection attempt creates a distinct, exclusive
`backend/data/private/signalr/<id>.signalr.jsonl` file, containing a versioned
manifest header and checked compressed envelopes (topic, payload, original
UTC receipt time). Files are flushed as they are written, restricted to
owner read/write on POSIX, ignored by Git, and excluded from Docker build
contexts. On Windows, keep the capture directory under your restricted
user ACL; POSIX permission bits do not implement Windows ACLs. The maximum
file size is 2 GiB per connection attempt; hitting the cap or an I/O failure
stops ingestion visibly. Reconnects create new files and do not reconstruct
missed data. A failed connection may leave a header-only file.

Captures contain **provider data, not fictional fixtures**; never commit,
publish or distribute them without separate permission. They do not contain
the access token, negotiation connection token, cookies or approval reference.
Malformed/out-of-scope or canonically invalid envelopes are counted by the
existing stage, not saved. The captured stream is consequently a checked
subset, not a lossless trace of all hub traffic.

To use a capture as an authorized offline parser regression input, verify it
with the original manifest and receipt times (no provider flag, token or
network needed):

```powershell
python -m scripts.verify_signalr_capture data/private/signalr/<id>.signalr.jsonl --confirm-private-authorization
```

Python tests can also iterate `read_signalr_capture(path)` and call
`decode_message(envelope, manifest)` or the shared `signalr_frames` function.
The existing synthetic fixtures and their tests remain independent.

## Reliability and validation limits

The transport requires HTTPS/WSS with TLS verification, blocks redirects
rather than forwarding credentials, caps negotiation and message buffers,
and exposes only aggregate handshake, subscription, envelope and capture
counts. The existing private lifecycle owns bounded retry/backoff and clears
state on an interrupted connection; a reconnect does not fill gaps. The
subscription and handshake must complete before data is delivered. There
are no fabricated lap, sector, race-order, DRS replacement or timing reports;
the existing parser still defines supported channels. Only real captured car
and location data are forwarded if they pass that parser. The stage may report
insufficient or stale data when coverage does not satisfy its existing checks.

Verification uses simulated authorized negotiation and hub traffic, a real
loopback WebSocket, and synthetic capture round-trips. No real F1 provider was
contacted during development. Live authentication, provider wire compatibility,
actual 2027 channel semantics, weekend throughput and real-session coverage
remain to be verified using the authorized active data source. Private
viewing/recording does not authorize production deployment or public display.
