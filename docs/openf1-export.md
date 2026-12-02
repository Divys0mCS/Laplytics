# Historical OpenF1 lap export

This command reads one historical OpenF1 lap and emits a canonical JSON
manifest and sample list. It makes no database connection. Install the backend
requirements in your development environment and run from the backend folder.

```powershell
python -m scripts.export_openf1_lap --session-key 9586 --driver-number 1 --lap-number 2 --session-id 1 --driver-id 1 --lap-id 1 --output openf1-lap.json
```

The first three arguments identify the OpenF1 lap. The three ID arguments
are caller-supplied Laplytics IDs. The example IDs are suitable for a
standalone export experiment. A future database integration must resolve
the actual identities before persisting observations. The file will be
created only if the output path is unused.

A lap's start in OpenF1 is approximate. The manifest records coverage at
the start and end and the largest gap between samples. The exporter keeps
observed speed and available controls by elapsed time. Track position,
distance alignment, and dashboard and database integration are separate
steps. Keep downloaded provider data out of the repository and release ZIP.
See the [OpenF1 documentation](https://openf1.org/docs/) for endpoint fields
and [OpenF1 access terms](https://openf1.org/) for the permitted usage tier.

## View an export in the local explorer

First create or import the corresponding lap metadata into your local
Laplytics database and obtain its session, driver, and lap IDs. Pass those
IDs to the exporter. Confirm that the numerical OpenF1 session and driver
refer to the same event and driver as the Laplytics records. The importer
checks the local IDs and lap number. Provider identities are still mapped
manually.

With host Python and the local database settings configured, import from
the backend folder:

```powershell
python -m scripts.import_canonical_trace openf1-lap.json
```

For Docker Compose, run from the repository root:

```powershell
docker compose -p racepulse-historical up --build -d --wait
docker compose -p racepulse-historical cp ./backend/openf1-lap.json backend:/tmp/openf1-lap.json
docker compose -p racepulse-historical exec backend python -m scripts.import_canonical_trace /tmp/openf1-lap.json
```

An import replaces the saved trace for that lap. Keep the export JSON if
you need its detailed coverage manifest. The explorer compares two OpenF1
traces by elapsed lap time and continues to compare distance-based CSV
traces by distance. Laps need a common axis to appear on the same chart.
Elapsed-time overlays use the provider's approximate lap start and
should not be treated as distance-aligned time-loss analysis.

## Verify two historical laps together

The local Compose backend can fetch and import both laps in one transaction.
Create or import the matching real lap timing records first. Use the numeric
OpenF1 session key and driver number plus two local lap IDs for that driver
and session. Replace all four placeholders. Confirm the mapping before
running because this command replaces the current trace on each selected lap.

```powershell
docker compose -p racepulse-historical up --build -d --wait
docker compose -p racepulse-historical exec backend python -m alembic current
docker compose -p racepulse-historical exec backend python -m scripts.verify_openf1_pair --session-key SESSION_KEY --driver-number DRIVER_NUMBER --lap-ids FIRST_LOCAL_LAP_ID SECOND_LOCAL_LAP_ID --confirm-mapping
```

The command reports the number of stored speed observations for each lap.
Open http://localhost:8000 and select the two imported laps. Both traces
should appear on the elapsed-time chart. Repeating the command replaces
the two traces in place. If either fetch or import fails, the transaction
rolls back.

## One-command Silverstone import

This preset imports Max Verstappen's qualifying laps 20 and 23 from OpenF1
session 9554. It creates any missing Laplytics metadata using the bundled
Silverstone event and driver metadata. It replaces the traces for the two
matched qualifying laps. The two imports commit together.

From the project root, reuse the private local .env with the password
for the existing Compose volume, then run:

```powershell
docker compose -p racepulse-historical up --build -d --wait
docker compose -p racepulse-historical exec backend python -m scripts.import_silverstone --apply
```

Select qualifying laps 20 and 23 in the explorer. A successful rerun reuses
their local IDs. Use the manual workflow above for other sessions.
