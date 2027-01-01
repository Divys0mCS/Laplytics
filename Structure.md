# Repository structure

- `backend/app/api/`: historical API and development streaming routes.
- `backend/app/database/`: database session, ORM entities and persistence support.
- `backend/app/models/`, `schemas/`, `services/`, `repositories/`: historical domain and API layers.
- `backend/app/live/`: source policy, normalization, telemetry contracts, fixture runtime, broker and persistence.
- `backend/app/live/staging/`: private provider staging, historical archive collection, replay, corpus coverage and operational review.
- `backend/app/ops/`: private release evidence and host observations.
- `backend/app/web/`, `backend/app/staging_web/`: historical comparison, synthetic live and private stage dashboards.
- `backend/analytics/`: descriptive lap, sector and telemetry analysis and visualization.
- `backend/scripts/`: historical import, verification, replay, staging and operational commands.
- `backend/alembic/`: schema migrations.
- `backend/tests/`: Python, frontend and browser regression tests.
- `docs/`: current data contracts, development and operations runbooks.
- `.github/workflows/`: automated checks.
- `docker-compose.yml`: isolated local historical deployment.

Private source archives and evidence remain outside version control.
