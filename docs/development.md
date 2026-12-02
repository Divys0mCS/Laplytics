# docs/development.md

# Development Guide

## Status
Reflects the current state as of Phase 1 (initial setup). See root `README.md` → "Development Roadmap" for the full phase plan.

## Prerequisites
- Python 3.x
- Git
- Docker & Docker Compose (for Postgres/Redis — optional until you're actually using them)
- Node.js + npm (only needed from Phase 5 onward, frontend)

## Getting the code
```bash
git clone <repository-url>
cd RacePulse
```

## Environment variables
Copy the example file and fill in real values locally:
```bash
cp .env.example .env
```
Never commit `.env` — it's already covered by the root `.gitignore`.

## Backend setup
```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
`requirements.txt` is organized by phase — only the current phase's block is uncommented. Uncomment a block (and re-run `pip install -r requirements.txt`) only when you actually reach that phase.

## Local infrastructure (Postgres + Redis)
```bash
docker compose up -d
```
Starts Postgres on `localhost:5432` and Redis on `localhost:6379`, matching the defaults in `.env.example`. The `backend`/`frontend` services in `docker-compose.yml` stay commented out until their Dockerfiles have real content (Phase 3 / Phase 5).

## Running tests

Unit tests never require an external database server:

```bash
cd backend
pytest tests/unit
```

Integration tests are **destructive**: they TRUNCATE every application table in
the configured test database before each test. They are opt-in and are skipped
unless all of these are true:

- `ENVIRONMENT=test` (exact value; `TEST`/`Test` are normalised, unknown values
  are rejected at startup)
- `TEST_DATABASE_URL`
- `RUN_INTEGRATION_TESTS=1`
- `--run-integration` is passed on the actual pytest command line

`PYTEST_ADDOPTS` and the `addopts` ini value cannot activate the destructive
tests; only the real invocation arguments count. The cleanup itself additionally
requires `ALLOW_TEST_DB_RESET=true` and a database that passes the safety
validator:

```bash
cd backend
export ENVIRONMENT=test
export TEST_DATABASE_URL=postgresql+pg8000://racepulse:racepulse@localhost:5432/racepulse_test
export RUN_INTEGRATION_TESTS=1
export ALLOW_TEST_DB_RESET=true
alembic upgrade head
pytest -m integration --run-integration
```

Safety rules enforced immediately before cleanup
(`backend/app/config/integration_safety.py`):

- production/development environments are refused;
- `TEST_DATABASE_URL` must be the URL the application engine resolved;
- the test database must not share host/port/database with `DATABASE_URL`, and
  its database name must differ even when a different hostname — including a
  Docker/service alias — points at the same server;
- a local database name may end in `_test`, `_tests`, `-test` or `-tests`
  (lowercase, exact case) to be trusted; remote databases are **not** trusted
  by name;
- a remote database must be listed as an exact endpoint in
  `TEST_DATABASE_ALLOWLIST`, using `backend://host:port/database` entries such
  as `postgresql://ep-example.neon.tech:5432/analytics` (comma-separated,
  exact database case, no credentials);
- pytest-xdist workers are refused, because they would truncate the same
  database concurrently.

Cleanup is PostgreSQL-only. On the exact connection that will run TRUNCATE,
the safety layer reads `current_database()`, `inet_server_addr()` and
`inet_server_port()`. `current_database()` is authoritative; the address and
port are inspected but are not treated as proof of physical server identity
because proxies, poolers, NAT and container networking can alter them. Local
endpoints must also report the validated port. No destructive SQL runs until
verification succeeds, and any failure rolls the transaction back.

Never point `TEST_DATABASE_URL` at development or production data — the
validator fails closed rather than relying on this warning. Alembic uses the
same resolver and the same target validation: in `ENVIRONMENT=test` it only
migrates a trusted `TEST_DATABASE_URL` (and refuses an untrusted or missing
one), while development and production use `DATABASE_URL`. In
`ENVIRONMENT=test`, a missing `TEST_DATABASE_URL` is a configuration error;
there is no fallback to `DATABASE_URL`.

Online migrations additionally verify the live connection (`current_database()`
plus server address/port) on the exact connection before configuring Alembic.
Offline migrations cannot connect, so only the static validation runs; it
refuses a reused `DATABASE_URL` database name and therefore different hostnames
that alias the prohibited database. A proxy that silently routes a different
database name cannot be detected in offline mode and must be verified by the
operator.

A plain `pytest` run stays read-only: integration tests are skipped unless the
opt-in above is present.

## Git conventions
Conventional Commits:

feat: add Driver model
fix: handle missing telemetry values
refactor: separate telemetry processing
test: add lap analysis tests
docs: update setup instructions
chore: dependency bump

Avoid vague messages like `update`, `changes`, `final`.

## Current project status
🚧 Early development — only the repository skeleton, `.env.example`, `docker-compose.yml` (Postgres/Redis), and phase-gated `requirements.txt` exist. No application code has been written yet.