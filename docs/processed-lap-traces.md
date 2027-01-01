# P21.2 — Private processed lap-trace comparison

The existing TracingInsights JSON review deliberately excludes processed
per-lap traces from the raw independent-observation and full-session replay
gates. This milestone adds a **separate** private store and time-domain viewer;
it does not make any source eligible for raw playback or public use.

## Inputs

Use an already-authorized local session directory outside the checkout
(or inside its ignored `backend/data/private/` subdirectory), containing
`session_info.json`, `drivers.json`, and per-driver `laptimes.json` and
`<lap>_tel.json` files. See
[processed historical source qualification](tracinginsights-qualification.md)
for the documented source shape and permission requirements. No source data
is downloaded or bundled.

The importer requires a source-reported terminal session status, known
driver identity and explicitly selected lap numbers that are present in the
timing list. It checks exact telemetry data keys, matching column lengths,
finite and strictly increasing relative time, measured-value envelopes and
binary brake encoding. It rejects an entire selection on any schema, identity,
bounds, missing-file or channel-envelope error. It retains source relative
time (including negative starting offsets), zero, and null/missing values
without interpolation. It limits selection to 12 distinct laps and four
drivers, 20,000 samples per lap, 100,000 total selected samples and the
reviewer's existing 4 MiB/file and 64 MiB total input limits. Position arrays
are structurally validated but not stored or shown, because the processed
coordinate units and alignment are not independently verified.

## Validate and privately import

From `backend/`, in a local development environment:

```powershell
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Nonsecret private use approval reference"
python -m scripts.import_processed_laps --session data/private/ti-session --lap AAA:1 --lap BBB:2 --confirm-private-authorization
```

The example driver/lap labels are fictional. Replace them with identities in
your authorized local files. Without `--apply` this validates the selection
and returns summary metadata only, without opening the database. The explicit
private approval reference is not an independent rights certification.

Enable `ENABLE_PRIVATE_WEEKEND_HISTORY=true` in the existing local `.env`,
use the local PostgreSQL database, and run `python -m alembic upgrade head`
before repeating the command with `--apply`. In Docker use the existing
`racepulse-historical` Compose project and copy authorized files into an
ignored private directory only if needed. Run the migration and import in
the local backend, not the public deployment. The importer refuses apply
outside development and non-local database hosts. It is intended for a
single private operator; never upload private files via the public app.

A source-session/driver/lap identity binds each scope to the exact metadata,
timing and trace file bytes using SHA-256 fingerprints. Exact repeats stay
unchanged; changed fingerprints or conflicting source/driver metadata cause
transaction rollback, not silent replacement. The additive migration keeps
the trace table separate from ordinary lap traces and live observations;
downgrade refuses to discard nonempty processed trace storage.

## Compare imported laps

Open `http://localhost:8000/processed.html` from the overview or weekend
history. Filter by season or source session key, choose a primary and an
optional distinct reference within the same declared source session, then
select speed, throttle, brake state, gear or RPM. The chart draws only the
source-relative time values and connects adjacent nonmissing values; gaps
greater than one second break the line. It does not compute a distance
axis, absolute timestamps, track map, inferred lap times or delta. Summary
counts show missing measurements and maximum within-lap time gap.

Both `GET /api/v1/processed-traces/laps` (paginated metadata) and
`GET /api/v1/processed-traces/compare` (one or two selected traces) are
private read-only endpoints, disabled by default and hard-gated in production.
Data responses are no-store. The service never initiates a provider
connection. This module is for processed historical comparison, **not**
raw F1 telemetry, live ingestion, independently measured lap coverage or
public redistribution.

Unit, integration, and browser acceptance use original fictional files.
Real-data parser acceptance remains pending authorized per-lap JSON files;
lap/weather CSVs and empty telemetry CSVs do not substitute for them.

For session-inventory navigation and interactive source-relative sample
inspection/playback, see the [historical workspace guide](historical-workspace.md).
