# P21.4 — Continuous private historical playback

Use already authorized local archives from one completed historical session.
The existing private staging viewer can now play ordered archive chunks on a
single playback timeline, retaining its normal state and driver traces across
boundaries. The public API, frontend state and production WebSocket routes
are unchanged; no live provider connection is enabled.

## Preflight and run

From the backend directory, using the installed backend environment:

```powershell
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Approved private data-use reference"
python -m scripts.run_live_stage --mode replay --chunk data/private/session-chunk-1 --chunk data/private/session-chunk-2 --confirm-private-authorization --preflight-only
python -m scripts.run_live_stage --mode replay --chunk data/private/session-chunk-1 --chunk data/private/session-chunk-2 --confirm-private-authorization --replay-speed 5
```

Open http://127.0.0.1:8765/ after starting playback. Supported speeds are
1x, 2x, 5x and 10x; existing single-archive replay still works. Stop the
process and restart it for a new playback epoch.

Each chunk must satisfy the existing archive validation rules. Use the
same manifest (including the declared driver set) in all chunks, in strictly
increasing, nonoverlapping source-time order. Limits are 24 chunks,
1.2 million total observations, six declared session hours, and the existing
30-minute/32 MiB/150,000-record per-chunk limits. Keep archives outside the
repository or under ignored backend/data/private, and do not use symlinks
for archive directories or files.

Preflight validates every chunk and records a digest of the manifest and
normalized ordered observations, not a digest of the original provider
response bytes. Only small descriptors and one parsed chunk are retained
at a time. The worker rechecks each chunk before emitting any of its
observations. Changed, missing or invalid inputs stop the source with
`archive_integrity_failed`; earlier accepted historical observations remain
accounted for, but the viewer is no longer marked ready.

One playback clock preserves source-time intervals, including gaps
between chunks. If local loading runs late, it extends the schedule rather
than immediately emitting a catch-up burst at the next boundary. Original
observation timestamps are not rewritten; local receipt timestamps are
generated during playback. No missing telemetry is interpolated.

Preflight is not proof of complete session coverage, actual provider
receipt times, official provenance, real-time network behavior or sustained
deployment readiness. Run the separate
[session coverage reviewer](historical-session-coverage.md) to measure
driver/channel coverage and gaps before making coverage claims.

Automated acceptance uses fictional local archives, including a
two-chunk private WebSocket state-continuity test and a chunked browser run.
A genuine complete-session acceptance run still requires authorized
full-session car/location archives.
