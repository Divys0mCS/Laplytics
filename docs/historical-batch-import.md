# P21.3 — Multi-directory private historical database expansion

Use the batch importer to prepare multiple authorized local race weekend
CSV folders and selected processed lap JSON traces as one bounded import.
It does not download files, verify provider rights, reconstruct raw packets,
or link coincident session/driver names across source namespaces.

## Prepare a local plan

Store a plan JSON outside version control, in the authorized private root
alongside the input directories. Example (fictional names):

```json
{
  "version": 1,
  "weekend": [
    {"directory": "weekend-a", "season": 2025, "event": "Fictional GP"},
    {"directory": "weekend-b"}
  ],
  "processed": [
    {"directory": "processed-session-a", "laps": ["AAA:1", "BBB:2"]}
  ]
}
```

The weekend selection uses the existing bounded, nonrecursive discovery;
optional season/event filters are exact. For processed traces, select
specific driver/lap identities from already authorized local JSON using
the existing private parser. Either source list can be omitted if not
available. All entries are relative to the selected private root; "." may
select the root itself. Absolute paths, escaping paths, symlinks, invalid
scopes, incomplete CSV pairs, malformed files, duplicate selected scopes and
conflicting source metadata are rejected. The plan is 64 KiB maximum, up to
eight entries, 48 weekend scopes/64 MiB paired CSVs, 120,000 lap rows,
24,000 weather rows, 48 processed laps and 200,000 processed samples in one
batch, with the existing per-input validation limits also in force.

## Preview before persistence

From `backend/`:

```powershell
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Nonsecret private historical use approval reference"
python -m scripts.import_history_batch --root /path/to/private/history --plan plan.json --confirm-private-authorization
```

The dry run does not open a database. Review the exact imported scopes,
separate processed CSV/JSON counts, excluded telemetry-file counts and
content fingerprint. The fingerprint binds the **selected** source inputs
and scopes rather than their directory paths or ignored files. Changed
selected bytes or scope require another review. Completeness of a racing
calendar, raw telemetry and cross-source identity are not verified.

Apply only after reviewing the dry run, in the local development instance
with `ENABLE_PRIVATE_WEEKEND_HISTORY=true` and migrations applied:

```powershell
python -m scripts.import_history_batch --root /path/to/private/history --plan plan.json --confirm-private-authorization --apply --expected-fingerprint YOUR_REVIEWED_SHA256
```

A reviewed fingerprint is required. Both source stores are written in one
transaction: exact repeats remain unchanged, and conflict or database
error rolls back the entire batch. The existing independent CLI workflows
remain available, and no new migration is needed. Do not publish source
files, reports or authorization references; the public deployment stays
read-only with private history disabled.

Browse `/weekend.html` for lap/weather imports and `/processed.html` for
time-domain comparison. Data stays in separate stores; neither page makes
raw or live claims. A full database expansion needs additional authorized
files, not just the importer.
