# Phase 13 — Private historical telemetry replay

The private stage now supports a third source class: a local archive of a
completed session. It replays saved car, location and optional position records
at their original relative source-time spacing, through the existing WebSocket
dashboard. This is historical playback, **not real-time Formula 1** and not
proof of live connectivity or training readiness. The operator is responsible
for checking archive provenance and all applicable access, retention and use
permissions. No provider request, token retrieval, subscription, DB write or
public deployment occurs in replay mode.

OpenF1 documents [historical and real-time access](https://openf1.org/docs/)
and [usage conditions](https://openf1.org/faq/). Historical data is available
without a paid live subscription for eligible uses; this is not a blanket
public redistribution or model-training license. Use only records you are
authorized to process and keep locally. Do not try to use the historical mode
during a live session or bypass provider access restrictions.

## 1. Prepare your local files

From the repository root, install Python 3.12 if not already available, then:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force data/private | Out-Null
```

Place authorized, actual OpenF1-shaped JSON arrays in the ignored
`backend/data/private` directory (or an approved secure directory outside Git).
The archive path is deliberately manual: no bulk downloader or external
provider traffic runs in the application.

| File | Required fields per record |
| --- | --- |
| sessions.json | session_key, meeting_key, session_name, date_start, date_end |
| drivers.json | session_key, driver_number, full_name (name_acronym optional) |
| car.json | session_key, meeting_key, driver_number, date; at least one valid car reading (speed, throttle, brake, n_gear, rpm, drs) |
| location.json | session_key, meeting_key, driver_number, date, x, y (z optional) |
| position.json (optional) | session_key, meeting_key, driver_number, date, position |

Select a completed session whose end was at least 30 minutes before now;
the local check does not certify provider availability. Supply one matching
session and driver set, and one overlapping time excerpt of car and location
observations. The total archive must fit 32 MiB, 150,000 records, a 30-minute
source span, and 256 KiB per record. Metadata is bounded to 2 MiB and 10,000
records per file. For a large session, prepare a shorter excerpt using an
authorized local export. No interpolation or inferred missing rows is done.
Wrong session/meeting/driver, out-of-window dates, invalid readings, malformed
JSON, empty supplied arrays or excess resource bounds reject the whole run.
Missing channels stay missing rather than being generated.

## 2. Prepare the explicit historical manifest

Choose the real positive session key from your authorized session metadata:

```powershell
$sessionKey = [int](Read-Host "Completed session key from your metadata")
.\.venv\Scripts\python.exe -m scripts.prepare_replay_manifest --sessions data/private/sessions.json --drivers data/private/drivers.json --session-key $sessionKey --output data/private/replay-manifest.json --confirm-private-authorization
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Nonsecret reference to approved private historical use"
```

The manifest is explicitly historical, never a live-provider manifest.
The reference is an operator declaration, not independent proof of permission.
Do not supply a provider token, commit archived data, or upload private output.

## 3. Run and view

```powershell
.\.venv\Scripts\python.exe -m scripts.run_live_stage --mode replay --manifest data/private/replay-manifest.json --car-data data/private/car.json --location data/private/location.json --replay-speed 1 --confirm-private-authorization
```

Open http://127.0.0.1:8765/ promptly. It begins streaming immediately and stops
at archive exhaustion (or the max runtime). Optional `--position
data/private/position.json` adds archived positions; `--replay-speed` supports
1, 2, 5, and 10. Restart the process to replay from the beginning. It is a
read-only, single-producer loopback viewer, not a seekable video player.
Do not tunnel, port-forward, deploy it publicly, or use it on a shared
untrusted host. Press Ctrl+C to stop. Delete archives when local retention
is no longer authorized.

## 4. Interpret the dashboard

- The header always identifies historical playback as NOT LIVE.
- Source timestamps are untouched. Receipt timestamps are locally generated
  playback delivery times and do not represent when the original provider
  released a record. A current reading must have been locally delivered within
  five seconds and be at most ten source-time seconds behind the latest
  replayed source observation.
- Car traces, raw coordinate positions and measured 15-source-second sample
  analytics use the existing bounded stage pipeline. Driver speed comparison
  requires <=500 ms original source skew. Missing data remains blank.
- Lap and sector reports are deliberately not replayed: approximate historical
  lap starts do not prove original release/completion timing. No synthetic
  lap timing or rankings are inserted. ML remains disabled.
- Private stage readiness means current local playback coverage only
  (classification `private_historical_replay`), never actual live readiness.
  When playback finishes, readiness returns inactive and the viewer can show
  retained historical traces. The operator monitor distinguishes replay from a
  provider source. Phase 12 external validation gates remain unchanged.

## Acceptance evidence and remaining work

P13.1 adds archive bounds, scope and permission validation; P13.2 adds timed
playback, freshness, read-only WebSockets and clear labels; P13.3 adds
Chromium acceptance and the operator workflow. Automated tests generate
fictional records locally, not real OpenF1 data. An actual authorized archive
still needs semantic review in the operator dashboard; a real live provider
connection, original receipt chronology, real model accuracy, and 24-hour
host reliability remain unverified. The public historical app is unchanged.
