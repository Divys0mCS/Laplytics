# Phase 14 — Private historical archive review

This phase adds a small, explicitly authorized historical OpenF1 collector,
archive quality review, local WebSocket benchmark, independent analytics
cross-check and combined review. OpenF1's [documentation](https://openf1.org/docs/)
and [access information](https://openf1.org/) distinguish free no-authentication
historical personal/educational use from paid real-time access. Check current
terms before collection, retention or other use. This path does not authorize
public redistribution, model training, real-time access or production release.

## 1. Collect a short historical sample locally

From the repository root, use Python 3.12 as in the
[historical replay guide](historical-replay.md). The following PowerShell
example selects a named completed session, not an active or latest session:
2023 Singapore qualifying (OpenF1 session 9161), two explicit drivers, and
a short UTC excerpt. Confirm that these identifiers, dates and permission
are appropriate for your private educational trial.

```powershell
cd backend
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Nonsecret reference to approved private historical use and retention"
.\.venv\Scripts\python.exe -m scripts.fetch_replay_archive --session-key 9161 --driver 81 --driver 55 --start 2023-09-16T13:03:30+00:00 --seconds 60 --output data/private/p14-singapore-sample --confirm-private-authorization --confirm-local-retention
```

The collector requests session metadata first and rejects sessions that have
not ended at least 30 minutes ago. It checks exact scope and date window,
requests one to four drivers, 1–120 seconds, and at most 14 requests spaced
at least 2.1 seconds apart per invocation, with no automatic retries.
Do not run multiple collectors concurrently, repeatedly retry a rate-limited
response, or coordinate around free-tier limits. The observed provider
rate limits are per account/IP as applicable; local pacing cannot enforce
other clients' usage. No live token, redirects, paid API or production app
route is used. Optional `--position` collects available archived position
reports; no position row is created if none exists in that window.
The validated archive is written to a new ignored private directory with
the manifest last. Existing output is never overwritten. Retain private
files only as authorized and protect local access; POSIX modes are restrictive,
but Windows access controls remain the operator's responsibility.
Do not commit the data, reports, reference or token.

## 2. Review data and analytics

```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_replay_archive --archive data/private/p14-singapore-sample --confirm-private-authorization
.\.venv\Scripts\python.exe -m scripts.verify_replay_analytics --archive data/private/p14-singapore-sample --driver 81 --reference 55 --confirm-private-authorization
```

The coverage review counts unique and duplicate observations, same-timestamp
conflicts, per-driver car/location availability, leading/trailing gaps relative
to the observed archive span, median sampling intervals, largest internal gap
and missing channels. The local diagnostic gate requires at least 10 seconds
of observed span, at least two car and location readings per selected driver,
max internal gaps ≤2 seconds, leading/trailing gaps ≤5 seconds, ≥90% complete
car samples, no conflicts and no values outside conservative diagnostic
envelopes. These thresholds are local engineering defaults, not official
provider specifications, lap completeness or accuracy certification. Raw
coordinates retain their provider frame; no metres conversion or track map
is assumed. Position events are optional and sparse.

The cross-check independently calculates selected-driver sample mean/peak
speed, throttle, brake share, sample count and aligned speed difference from
raw records delivered in source-time order using a virtual 1x receipt clock.
It checks original car/location timestamps, normalized values and availability,
with no future observation used. It requires at least one available aligned
comparison and no mismatches/conflicts or truncated reference windows. It
does not establish original provider availability or validate lap timing,
physical sensor accuracy or ML.

## 3. Benchmark and combined acceptance

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_replay_archive --archive data/private/p14-singapore-sample --driver 81 --reference 55 --confirm-private-authorization
.\.venv\Scripts\python.exe -m scripts.review_replay_archive --archive data/private/p14-singapore-sample --driver 81 --reference 55 --confirm-private-authorization
```

Ingestion throughput measures processing of an already loaded archive with
Python allocation tracing enabled. It excludes provider I/O, JSON archive
loading, the database and deployment traffic. Allocation peak is Python
traced memory, not RSS. The WebSocket benchmark opens an actual temporary
loopback socket, plays the excerpt at 10x, and measures time from local
playback delivery to viewer receipt for newly visible selected-driver car
observations. Its cadence is 100 ms, not the production dashboard's default.
It reports p50/p95/max, message count, largest snapshot and record accounting.
It accepts excerpts of at most 120 seconds and four drivers. No latency or
throughput number is a live-source latency measurement or capacity guarantee.
The combined review checks quality, analytics and packet accounting and
returns 0 for a passed private review, 3 for a limited review, 2 if rejected
or interrupted. A successful review cannot enable production live streaming,
approve rights, or certify real ML. Archive provenance remains operator-declared.

The offline CI self-test generates fictional data and only connects to a
local test socket. It returns classification `synthetic_self_test` and
assessment `synthetic_only`, never genuine archive or live evidence:

```powershell
.\.venv\Scripts\python.exe -m scripts.review_replay_archive --self-test
```

## 4. View the actual historical excerpt

```powershell
.\.venv\Scripts\python.exe -m scripts.run_live_stage --mode replay --manifest data/private/p14-singapore-sample/manifest.json --car-data data/private/p14-singapore-sample/car.json --location data/private/p14-singapore-sample/location.json --replay-speed 1 --confirm-private-authorization
```

Open http://127.0.0.1:8765/ immediately. The archive is historical, not live.
The public historical application and Phase 12 release gates remain unchanged.
Real live provider handshake, original timing availability, sustained official
session processing, ML validation and 24-hour hosting are independent remaining
operational checkpoints.
