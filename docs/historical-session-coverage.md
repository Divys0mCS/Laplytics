# Multi-session historical telemetry coverage

Review coverage across multiple historical circuits and process ordered session
chunks with bounded resources. The public historical service is unchanged.
A replay review does not certify live provider availability.

## P15.1 — Review separately scoped archives

Use the [Phase 14 historical collector](historical-replay-review.md) or other
authorized local archives. Verify each circuit identifier against the actual
provider session metadata and record it privately. Supply three to eight
distinct completed **meetings**, not three excerpts from the same event.
Archive fingerprints bind the source manifest and actual ordered packet
contents; they are not proof of provenance or circuit identity. The tool
requires the same archive-level coverage gate from P14 for each sample and
at least three declared distinct circuits.

Example (paths and identifiers are illustrative, use locally verified ones):

```powershell
cd backend
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Approved private data-use reference"
.\.venv\Scripts\python.exe -m scripts.review_replay_corpus --sample 61 data/private/p14-singapore-sample --sample 2 data/private/p15-silverstone --sample 39 data/private/p15-third-circuit --confirm-private-authorization
```

These are selected-driver excerpts, not full race coverage. Do not repeatedly
retrieve large volumes, circumvent access or rate limits, or share raw archives.
An invalid provider record rejects the archive; no automatic repair or retry
silently promotes it into accepted data.

## P15.2 — Ordered session chunks

```powershell
.\.venv\Scripts\python.exe -m scripts.review_replay_session --chunk data/private/session-chunk-1 --chunk data/private/session-chunk-2 --confirm-private-authorization
```

Prepare the chunks from already authorized local material. Each is subject to
existing 30-minute/32 MiB/150,000-record limits. All chunks must have exactly
the same completed session and selected driver manifest, appear in increasing
source-time order and not overlap. The review accepts up to 24 chunks, six
declared session hours and 1.2 million total records, loading only one chunk
at a time. It runs the existing state consumer and takes source-time snapshots.
It checks leading, trailing and cross-chunk gaps per driver/channel, record
accounting, conflicts and stale observations. A full-window pass requires
car/location observations for every declared driver, all gaps ≤2 source
seconds, boundary gaps ≤5 seconds and ≥90% complete car samples; this is a
strict local engineering threshold, not proof of official coverage.

The clock is virtual: receipts are mapped onto original source offsets, with
no sleep or actual provider receipt reconstruction. Wall time is local
processing, not sustained wall-clock operation; the traced allocation peak
includes chunk loading, not full process RSS. It does not verify all race
entrants, network performance, or 24-hour host uptime. Small genuine
excerpts should return limited coverage, even if processing/accounting pass.

```powershell
.\.venv\Scripts\python.exe -m scripts.review_replay_session --self-test
```

The self-test generates a fictional one-hour session of two drivers and four
chunks (14,400 observations). It makes no external network requests and cannot
be counted as genuine full-session evidence.

## P21.4 — Continuous playback from approved chunks

After preparing and reviewing chunks, use the
[private chunked historical viewer](chunked-historical-playback.md) to replay
them continuously over the existing staging WebSocket. Preflight and playback
are distinct from the coverage certification above.
