# Private historical weekend history

For multi-directory CSV and selected processed JSON batches, see the
[private historical batch importer](historical-batch-import.md).

See the [imported coverage inventory](historical-import-coverage.md) for
season/event/session filters and exact counts across stored imports.

The TracingInsights-style lap and weather CSV exports are **processed lap-level
data**. They are useful for lap/sector timing, checkpoint speeds, tyres and
weather, but are not original car/location packets or full high-frequency
telemetry. No raw observations or distance traces are fabricated.

Keep the source files in a private directory outside the checkout. Confirm
permission for private storage and display; do not assume public redistribution
rights. Files must match the exact declared season, event and session:

```text
2025-Fictional GP-Practice 1.csv
2025-Fictional GP-Practice 1-weather.csv
2025-Fictional GP-Race.csv
2025-Fictional GP-Race-weather.csv
```

## Validate locally (no database writes)

From `backend/`:

```powershell
python -m scripts.import_weekend_history --directory "/path/to/private/files" --season 2026 --event "Australian Grand Prix" --session "Practice 1" --session "Practice 2" --session "Practice 3" --session "Qualifying" --session "Race" --confirm-private-authorization
```

The CLI checks that each lap and weather pair exists, validates column names,
row widths, numeric units, timing aliases, session-relative offsets, unique
driver/lap identities, weather chronology and resource limits. Missing timed
laps, unknown flags and absent weather/channel readings remain null. No result
is emitted for a partial batch on validation failure. The lap and weather file
hashes bind imported bytes without storing file paths.

## Save to local PostgreSQL and view

For a private local Docker installation, preserve your existing .env, set
`ENABLE_PRIVATE_WEEKEND_HISTORY=true`, then rebuild:

```powershell
docker compose -p racepulse-historical up --build -d
docker compose -p racepulse-historical cp "C:/path/to/private/files" backend:/tmp/weekend-input
docker compose -p racepulse-historical exec backend python -m scripts.import_weekend_history --directory /tmp/weekend-input --season 2026 --event "Australian Grand Prix" --session "Practice 1" --session "Practice 2" --session "Practice 3" --session "Qualifying" --session "Race" --confirm-private-authorization --apply
```

Check the copy destination contains the files directly; adjust the directory
argument if needed. Browse http://localhost:8000/weekend.html. Choose a session
and two drivers. The page displays recorded lap time, sectors, checkpoint speed,
source flags, tyre labels and session weather. The optional accuracy filter
uses explicit source flags only; it does not certify official lap validity.

For a host development install, run the CLI with `--apply` after setting
`ENVIRONMENT=development`, `ENABLE_PRIVATE_WEEKEND_HISTORY=true`,
`DATABASE_URL` to a local PostgreSQL instance and running `alembic upgrade head`.

The five-session transaction is atomic; byte-identical imports are unchanged,
and differing fingerprints at the same declared session scope are rejected.
This separate store avoids linking processed driver numbers to existing
OpenF1 or historical database identities without an independently verified
crosswalk. The format stores one bounded session document (up to 5,000 laps
and 1,000 weather observations) per row; catalog reads select only metadata,
and detail reads return chosen drivers' laps plus the session's weather.
Use an explicitly authorized local, single-operator deployment; the private
API is disabled by default and hard-blocked in production, with no-store
responses. There is no browser-based upload or public sharing endpoint.

Do not commit CSV files, stored data or raw evidence. For future corrections,
review changed fingerprints and preserve/export the old session before
explicit replacement; there is no silent overwrite or destructive downgrade.
The existing OpenF1 historical explorer and raw archive replay are unchanged.

## Bulk discovery across weekends

For a flat authorized directory, use discovery instead of repeating session
names:

```powershell
python -m scripts.import_weekend_history --directory "/path/to/private/files" --discover --confirm-private-authorization
```

Optionally add `--season 2026` and/or `--event "Australian Grand Prix"` to narrow
the batch. The default is validation only. Discovery reports complete and
incomplete pairs, unsupported/empty telemetry files, and aggregate coverage.
An incomplete pair blocks the entire discovery batch (exit 3); select
complete sessions explicitly or supply the missing counterpart. Nonempty
`-Tel.csv` files are reported as unsupported by this *lap-level* importer,
not interpreted as raw observations. Empty telemetry files do not count as
coverage. Unrecognized CSV names are counted, not read. Discovery is
nonrecursive, excludes symbolic links, and is limited to 24 complete sessions
and 32 MiB per batch. Use `--apply` only on a private local development
database after validation. The entire batch commits atomically.
