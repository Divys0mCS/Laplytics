# RacePulse — Issues List

**Audit date:** 2026-11-30 · **HEAD:** `30fb376` (branch `seed-script`, 4 modified files, 1 untracked test)
**Method:** full static read of all source, tests, docs, configs and datasets (excluding `.venv*`, `node_modules`, `.git`), plus runtime probes of the app, OpenAPI, `/health`, `/health/ready` and `/api/v1/analysis/pace`.
**Related:** [`PLAN.md`](PLAN.md) · [`IMPROVEMENTS.md`](IMPROVEMENTS.md)

## How to read this

| Severity | Meaning |
|---|---|
| **P0** | Blocks a stated deliverable or makes a core claim false. Fix before anything else. |
| **P1** | Major: wrong behaviour, missing pillar, or a trap that will cost days later. |
| **P2** | Moderate: correctness/robustness/design debt with a workaround. |
| **P3** | Minor: polish, consistency, hygiene. |

**Important caveat about running tests:** the suite was **not executed** during this audit. Postgres is not running on `localhost:5432`, and this session's sandbox blocks pytest's temporary-directory writes. Both are environment facts, but the harness itself has independent defects (`ISS-041`, `ISS-042`) that make the suite unrunnable locally and misleading in CI. Findings below are therefore based on code paths, schemas, migrations and direct probes — each is evidenced with `file:line`.

## Summary

| Severity | Count |
|---|---|
| P0 | 8 |
| P1 | 14 |
| P2 | 31 |
| P3 | 3 |
| **Total** | **56** |

By area: product/vision 11 · backend 13 · data & analytics 10 · ML & research 6 · tests/CI 7 · docs/ops 9.

**Top 10 priorities, in fix order:** `ISS-012` (4 broken PUTs) · `ISS-041` + `ISS-042` (test harness) · `ISS-001` (empty frontend) · `ISS-002` (orphaned ML) · `ISS-003` (no deviation analysis) · `ISS-035` (weak ML evaluation) · `ISS-004` (analysis API ignores DB) · `ISS-005` (no real ingestion) · `ISS-050` (dataset too small + misdescribed) · `ISS-048` (docs contradict code).

---

## A. Product & vision gaps

### ISS-001 · P0 · The entire frontend is empty placeholder files
- **Where:** `frontend/**` — all 19 files are 0 bytes: `package.json`, `tsconfig.json`, `app/layout.tsx`, all 8 pages, all 5 components, `lib/api.ts`, `lib/types.ts`, `lib/utils.ts`, `Dockerfile`.
- **Problem:** there is no Next.js application at all — no dependency manifest, no build, no page, no chart, no API client. The "working dashboard" in the Essential tier (§16) and all six application areas (§12) are absent.
- **Evidence:** `Get-ChildItem frontend -Recurse | Length` → every entry `0`; `frontend/package.json` content is empty.
- **Fix:** scaffold a real app (Phase 5) or remove the directory from the repo until it exists. Empty files create a false impression of progress and cannot be built or linted.

### ISS-002 · P0 · Expected-speed prediction is orphaned — no call path from data or API
- **Where:** `backend/analytics/prediction/expected_speed.py` (only consumer is `backend/tests/unit/test_expected_speed.py`).
- **Problem:** the research core is unreachable. No route, service, script or page imports `ExpectedSpeedPredictor`/`LapTelemetry`. There is no endpoint to train, evaluate, list models, or fetch predictions, so the platform cannot demonstrate expected-speed analysis at all.
- **Evidence:** repository-wide grep for `ExpectedSpeedPredictor|LapTelemetry` returns only the module and its test.
- **Fix:** Phase 3.5–3.6 in `PLAN.md` — dataset builder + registry + `POST /prediction/evaluate`, `GET /laps/{id}/expected-speed`.

### ISS-003 · P0 · Performance deviation analysis does not exist
- **Where:** nowhere. No `deviation`, `delta_v`, `anomaly`, `interval` or `repeated` code exists outside docstrings.
- **Problem:** the project's stated contribution (§5 Part B, §11, §14) is the analysis of `Δv = v_actual − v_predicted` — interval localisation, sector attribution, repetition, evidence. Zero of it is implemented. What exists is descriptive analytics plus an unused regression module.
- **Evidence:** grep for `deviation|anomal|isolation|LocalOutlier` over `backend/` → no matches.
- **Fix:** Phase 4 — define τ, interval segmentation, repetition score, uncertainty, templated evidence object; then API + UI.

### ISS-004 · P0 · Analytics endpoints ignore the database and all user selection
- **Where:** `backend/app/api/routes/analysis.py:23-60`, `backend/app/api/routes/telemetry.py:17-38`.
- **Problem:** all five analytics endpoints take **no parameters**. They recompute `Path(__file__).resolve().parents[3] / "data/sample/sample_laps.csv"` on every request. A user cannot choose event, circuit, session, driver or lap — the exact interaction in §8 and §18 of the vision is impossible. The same path construction is copy-pasted four times.
- **Evidence:** `analysis.py` declares `def get_pace_analysis() -> dict:` with no query params; `telemetry.py:24-31` repeats the path expression.
- **Fix:** Phase 2.4 — repository-backed endpoints keyed by `session_id`/`lap_id` with filters; one `get_sample_paths()` helper until then.

### ISS-005 · P1 · No real ingestion adapter (no FastF1, no dataset registry)
- **Where:** `backend/analytics/loaders/` — only `csv_loader.py` and `telemetry_loader.py`.
- **Problem:** §8 lists FastF1 and public/uploaded datasets as the data strategy; the repo supports exactly one denormalised flat CSV shape. There is no adapter interface, no caching, no channel-availability reporting, no licence guard, no upload endpoint.
- **Evidence:** no `fastf1` import or dependency anywhere; `requirements.txt` has no FastF1/parquet/pyarrow.
- **Fix:** `IMP-002`; introduce an `IngestAdapter` protocol and one FastF1 implementation (Phase 1.3).

### ISS-006 · P1 · No live/replay pipeline, no WebSockets; Redis declared but unused
- **Where:** `docker-compose.yml:26-38` (Redis), `backend/app/config/settings.py:14` (`redis_url`); no consumer.
- **Problem:** pillar 5 and the Level-2 differentiator are entirely absent. No replay source, no incremental state, no WS endpoint, no connection-health model.
- **Evidence:** grep `websocket|stream|replay` over `backend/` → no matches; `redis` only appears in settings.
- **Fix:** Phase 6 (`IMP-018`). It is a legitimate deferral per §16, but it must not be described as implemented.

### ISS-007 · P1 · Two parallel model universes that disagree
- **Where:** `backend/app/models/*` (domain) vs `backend/app/database/models/*` (SQLAlchemy).
- **Problem:** the domain `Driver` has `number` and `team`; `DriverModel` has neither. Domain `Lap` carries `driver` and `session` but no `team`; `LapModel` requires `team_id`. `SessionType` exists twice (enum in `app/models/session.py:4`, `Literal` in `app/schemas/session.py:5`, CHECK constraint in the migration). Any conversion between them is ad-hoc and lossy, so analytics and API can silently disagree about the same lap.
- **Evidence:** `app/models/driver.py:4-7` vs `database/models/driver.py:11-24`; `app/models/lap.py:10-29` vs `database/models/lap.py:17-60`.
- **Fix:** pick one canonical representation. Recommended: DB models as persistence, explicit mappers to typed analytics dataclasses; delete the duplicate domain classes or make them the single source and derive schemas from them.

### ISS-008 · P1 · Telemetry has no persistence layer
- **Where:** `backend/app/models/telemetry.py` (in-memory only); no telemetry table in `backend/alembic/versions/`.
- **Problem:** samples only exist for the duration of a request/script. Nothing can be replayed, compared across runs, versioned, or joined to laps in SQL. The shared historical/live engine has no storage substrate.
- **Evidence:** six migrations exist (drivers, teams, tracks, races, sessions, laps); none creates telemetry.
- **Fix:** Phase 1.2 migration `telemetry_samples` with `(lap_id, distance_m)` index and a uniqueness rule.

### ISS-009 · P1 · No experiment or model-artefact persistence
- **Where:** `analytics/prediction/expected_speed.py` — models live in `self.models` for the object's lifetime.
- **Problem:** no `joblib`/ONNX/pickle, no metrics table, no run manifest, no way to answer "which model produced this prediction, trained on what?". This directly undermines the reproducibility principle (§19, §5) and makes the Prediction Lab impossible to audit.
- **Evidence:** `expected_speed.py:126-130` assigns `self.models` and nothing persists it; no `analysis_runs` table.
- **Fix:** `IMP-003` + `IMP-006` — artefact directory + JSON manifest + `analysis_runs` table.

### ISS-010 · P2 · No tyre/stint model; `tyre_analysis.py` is an empty file
- **Where:** `backend/analytics/analysis/tyre_analysis.py` (0 bytes); no compound/stint fields anywhere.
- **Problem:** §8 promises tyre/stint analysis; it cannot exist without `compound`, `stint`, `tyre_age` data.
- **Fix:** add columns/table (Phase 1.2 / 1.11) or delete the placeholder and the roadmap claim.

### ISS-011 · P2 · No session context, so "context-aware" has no context to be aware of
- **Where:** `backend/app/database/models/session.py:10-55` — only `race_id` and `session_type`.
- **Problem:** weather, track temperature, air temperature, fuel load, compound, track status (dry/wet/SC) are absent. The research question is explicitly context-aware; without these fields the only context available is `distance_pct`.
- **Fix:** extend `sessions`/`laps` in Phase 1.2; record which fields are genuinely available per source and report coverage rather than imputing.

---

## B. Backend API & persistence defects

### ISS-012 · P0 · Five of six `PUT` endpoints called service methods that did not exist
- **Where:** `api/routes/sessions.py:85` → `SessionService.update_session`; `routes/drivers.py:72` → `DriverService.update_driver`; `routes/teams.py:72` → `TeamService.update_team`; `routes/tracks.py:74` → `TrackService.update_track`; `routes/laps.py:125` → `LapService.update_lap`.
- **Problem:** only `RaceService` defined an `update_*` method (`database/services/race_service.py:60`). The other five routes raised `AttributeError` on call, which the global handler turned into **HTTP 500**. Worse, `laps.py:45-46` caught `Exception` and re-raised it as a 500 with `str(e)`.
- **Evidence:** at audit time, grep of all `def update_` in `app/database/services/` found exactly one (race).
- **Fix:** implemented in the corrective passes — six update services, presence-aware `UpdateModel` schemas, route field forwarding, session 409 mapping, OpenAPI/docs updates, and 85 corrective tests.

**Status (updated 2026-11-30):**

| Milestone | State | Evidence |
|---|---|---|
| Application-layer implementation (routes, services, schemas) | ✅ **Complete** | all six endpoints; `UpdateModel` presence rules; 85 corrective tests pass |
| SQLite verification | ✅ **Complete for tested paths** | 281-test update regression; in-memory SQLite tests for conflict, CHECK, null-sector clearing, post-failure session reuse |
| PostgreSQL verification | ⏳ **Pending** | no PostgreSQL executed; pg8000 409 path and constraint-name mapping unverified |
| Nullable-sector ORM/migration contract | ❌ **Unresolved** | `ISS-017`/`ISS-018`; scoped separately in [`docs/tasks/db-contract-nullable-sectors.md`](docs/tasks/db-contract-nullable-sectors.md) |
| **ISS-012 overall** | **OPEN** | close only after PostgreSQL verification and the database-contract decision |

**Failure classification note:** `tests/unit/test_database_lap.py::test_lap_columns_are_non_nullable` is **not** an environmental failure. It fails because the ORM marks the sector columns nullable while the Alembic migration keeps them `NOT NULL`. It is the contract signal for the separate database task, not noise.

### ISS-013 · P1 · Business errors become 500s, and internals leak to clients
- **Where:** `session_service.py:21-22` (`raise ValueError("Race … does not exist")`), `race_service.py:26-27`, `routes/laps.py:45-46`.
- **Problem:** missing-parent and duplicate cases should be 404/409/422. Only the lap route maps a subset of errors; session/race/team/track/driver routes have no mapping at all, so a bad foreign key returns 500. `laps.py` also returns `detail=str(e)` for arbitrary exceptions, exposing internal messages.
- **Fix:** define a domain exception hierarchy (`NotFound`, `Conflict`, `InvalidReference`, `ValidationFailure`) and register FastAPI exception handlers once (`IMP-014`); never `str(e)` for unexpected errors.

### ISS-014 · P2 · `Session` is undefined in `main.py`'s readiness annotation
- **Where:** `backend/app/main.py:50` — `def readiness_check(db: Session = Depends(get_db))` with no `Session` import.
- **Problem:** under Python 3.14's deferred annotations (PEP 649) the module still imports, so the app starts and OpenAPI generates (verified 200). But any annotation introspection — `typing.get_type_hints`, some tooling, future FastAPI internals — raises `NameError: name 'Session' is not defined` (reproduced). It is also a guaranteed `ruff` F821 error.
- **Evidence:** probe: `m.readiness_check.__annotations__` → `NameError` at `main.py:50`; `'Session' in vars(app.main)` → `False`.
- **Fix:** `from sqlalchemy.orm import Session` (or annotate `db: object`); add ruff to CI so this class of bug cannot land.

### ISS-015 · P2 · `/health/ready` reports HTTP 200 while the database is unhealthy
- **Where:** `backend/app/main.py:49-56`.
- **Problem:** the failure is swallowed into `{"database": "unhealthy"}` with a 200. Any orchestrator/load balancer will route traffic to a backend that cannot serve a single query.
- **Evidence:** verified probe with Postgres down → `200 {'status': 'ready', 'database': 'unhealthy'}`.
- **Fix:** return `JSONResponse(status_code=503, …)` when `db_status != "healthy"`; keep `/health` as liveness.

### ISS-016 · P2 · A catch-all `Exception` handler flattens real failures
- **Where:** `backend/app/main.py:38-41`, `api/error_handlers.py:27-41`.
- **Problem:** `ResponseValidationError` (a genuine contract bug) is converted to an opaque 500; `logger.exception(..., exc_info=exc)` logs with a weird `exc_info` value; there is no request id, no error code, no correlation between the log line and the response.
- **Fix:** log with `exc_info=True`, include a generated request id in both log and body, and let validation errors surface as 500 *with* an alert-level log (or a dedicated handler). `IMP-016`.

### ISS-017 · P2 · `LapResponse` / `LapCreate` / ORM disagree about nullable sectors
- **Where:** `backend/app/schemas/lap.py` (`LapCreate` 15-17 required; `LapUpdate` 38-40 nullable; `LapResponse` 65-67 nullable) vs `backend/app/database/models/lap.py:47-60` (OR M nullable) vs `alembic/versions/20fac4daab_create_laps_table.py:31-38` (`NOT NULL`).
- **Problem:** the response and update paths now allow `NULL` sectors, but the API cannot *create* one and the migrated database rejects one. The seeder writes `None` for missing sectors (`seed_historic_data.py:292-294`). The contract is three-way inconsistent; the resolution is a product/schema decision, not a code tweak.
- **Fix:** resolve together with `ISS-018` in [`docs/tasks/db-contract-nullable-sectors.md`](docs/tasks/db-contract-nullable-sectors.md). Do not fold this into `ISS-012`; it spans model, migration, seeder, create schema and tests.

### ISS-018 · P2 · Migration drift: the `laps` migration does not match the model
- **Where:** `alembic/versions/20fac4daafab_create_laps_table.py:31-38` (NOT NULL, strict CHECKs) vs the uncommitted `models/lap.py` change (nullable, `OR IS NULL`).
- **Problem:** `alembic upgrade head` on a fresh database produces a schema that differs from the ORM. The drift is uncommitted, so CI (which runs migrations) exercises a schema the app does not describe. No migration accompanies the model change. This is why `test_lap_columns_are_non_nullable` fails — that failure is **contract evidence, not an environmental flake**.
- **Fix:** follow [`docs/tasks/db-contract-nullable-sectors.md`](docs/tasks/db-contract-nullable-sectors.md): decide the contract, add a reviewed revision (or revert the model/seeder/response), update the stale test, and add `alembic check` to CI (`IMP-004`).

### ISS-019 · P2 · Foreign keys are unindexed beyond one composite unique
- **Where:** `database/models/lap.py:22-35, 95-100`.
- **Problem:** `laps.driver_id` and `laps.team_id` have no index; `uq_laps_session_driver_lap` covers `session_id` only as a prefix. Driver-level and team-level queries ("all laps by driver") will table-scan. Race/session lookups are similarly unindexed on `races.season`, `races.track_id`, `sessions.race_id` (the unique constraint covers `race_id` there, which helps).
- **Fix:** add `index=True` / explicit indexes on `laps(driver_id)`, `laps(team_id)`, `races(season)`, `races(track_id)`.

### ISS-020 · P2 · Repository layer commits the transaction
- **Where:** `database/repositories/race_repository.py:30-32` — `delete()` calls `self.db.commit()`; every other repository only `flush()`es.
- **Problem:** inconsistent layering: services own commit/rollback everywhere except this one method, so `RaceService.delete_race` commits twice and a future multi-step use case cannot roll back atomically.
- **Fix:** remove the commit from the repository; let the service own the unit of work.

### ISS-021 · P2 · No natural-key uniqueness on reference data
- **Where:** `database/models/track.py`, `team.py`, `driver.py`, `race.py` — only PKs and CHECKs.
- **Problem:** `races(season, round_number)`, `tracks(name)`, `teams(name)`, `drivers(name)` can all be duplicated. The seed script's `_get_or_create` does a SELECT-then-INSERT without a constraint, so a concurrent or repeated import can create duplicates that then split lap history across two "Max Verstappen" rows.
- **Fix:** add unique constraints (respecting real-world caveats: driver numbers change teams; track names vary by sponsor) and `ON CONFLICT`-style upserts.

### ISS-022 · P2 · Settings module: import-time prints, dead production guard, global engine
- **Where:** `backend/app/config/settings.py:24-38`, `backend/app/database/connection.py:8-18`.
- **Problem:** (a) three `print()` calls fire on every import (they appear in every test and CLI run, as seen in probes); (b) `model_validate` is overridden but pydantic-settings never calls it on `Settings()`, so the "SECRET_KEY required in production" guard **never runs** — `backend/.env.example:47-48` documents behaviour that does not exist; (c) the engine and session factory are created at import time with the settings singleton, which is what makes the test harness (`ISS-042`) so hard to redirect.
- **Fix:** remove prints, use a `model_validator(mode="after")`, wrap settings in `lru_cache`, and build the engine in a factory/lifespan so tests can inject a URL. `IMP-015`.

### ISS-023 · P2 · Default CORS origins cannot match the documented frontend
- **Where:** `backend/app/config/settings.py:13` — `cors_origins: str = "http://localhost,http://127.0.0.1"`; `docs/../.env.example` uses `http://localhost:3000`.
- **Problem:** CORS matching is origin-exact (`scheme://host:port`), so `http://localhost` does not authorise `http://localhost:3000`. A developer who runs the backend without the `.env` override gets a browser-blocked frontend and a confusing failure.
- **Fix:** default to `http://localhost:3000,http://127.0.0.1:3000`; parse into a list with validation.

### ISS-024 · P2 · API surface is unfiltered CRUD; updates are all-optional PUTs
- **Where:** all `api/routes/*.py` list endpoints (`skip`/`limit` only); `schemas/{driver,team,track,race,session,lap}.py` update models with every field optional; no PATCH.
- **Problem:** (a) no filtering (`season`, `driver`, `session`), sorting or total-count metadata, so a UI cannot paginate properly; (b) `PUT` with an all-`None` body is a no-op that returns 200, and partial updates are impossible to express semantically; (c) `limit` is capped at 100 with no cursor, which will not scale to telemetry.
- **Fix:** `IMP-012` — resource-oriented routes, filter/sort params, envelope `{items, total, next_cursor}`; require at least one field on update or switch to PATCH semantics.

---

## C. Data & analytics correctness

### ISS-025 · P2 · `TelemetrySample` accepts NaN distances
- **Where:** `app/models/telemetry.py:13-16` — `if self.distance_m < 0: raise`.
- **Problem:** `NaN < 0` is `False`, so a NaN distance passes validation and then poisons sorting, resampling and percent-distance maths. (`lap_time_seconds` in `Lap` correctly validates the good condition — this site does not.)
- **Fix:** `if not math.isfinite(self.distance_m) or self.distance_m < 0`; apply the same pattern to speed/RPM/gear.

### ISS-026 · P2 · Transformer hard-fails when a sample exceeds nominal track length
- **Where:** `analytics/processing/transformer.py:24-28`.
- **Problem:** real lap distance channels routinely end a few metres past the official length (loop closure, GPS drift, timing-line offset). A single such sample rejects the whole lap, so ingestion will fail on real data for a non-issue.
- **Fix:** allow a tolerance (e.g. 1 % or 100 m), clamp/warn, and record the overshoot as a data-quality metric.

### ISS-027 · P1 · No lap-validity filtering for pace and consistency
- **Where:** `analytics/analysis/*.py` consume every `Lap` passed in; `LapModel` has no validity flag.
- **Problem:** out-laps, in-laps, pit stops, safety-car laps and deleted laps are all included in "average pace" and "consistency stdev". This is the single most common way amateur telemetry analyses produce wrong conclusions, and it directly inflates both metrics. The seed data is too clean to expose it.
- **Fix:** Phase 2.1 — `is_valid`/`lap_type` on `laps`, derived at ingest (pit detection from speed trace or FastF1 flags), and statistics computed over valid laps only, with the excluded count returned.

### ISS-028 · P1 · No standard lap-alignment contract
- **Where:** `expected_speed.py:60-78` concatenates raw per-lap arrays; `speed_trace.py` resamples only when the caller passes `resample_step_m`.
- **Problem:** comparison assumes samples already share a distance grid, but each lap can have a different sample count and spacing. There is no single "align these laps" function, so charts, ML and (future) deviation will each invent their own interpolation — the classic source of "why do these two traces disagree?" bugs.
- **Fix:** one `align_laps(laps, grid)` producing a shared `distance_pct × lap` matrix, used by every consumer (`IMP-001`).

### ISS-029 · P2 · Resampler is O(n²) and rejects duplicate distances
- **Where:** `analytics/processing/resampler.py:64-68` — `next(i for i, d in enumerate(distances) if d >= target)` inside the output loop; `:28-32` raises on equal distances.
- **Problem:** for 5 000 input samples on a 5 000-point grid this is ~12.5 M comparisons per lap, on an 8 GB laptop, per request. And duplicate distances (common with 10 Hz GPS) abort the whole resample even though averaging them is the obvious behaviour.
- **Fix:** `np.searchsorted` on a NumPy array; aggregate duplicates by mean before interpolation; vectorise the interpolation.

### ISS-030 · P2 · Loader identity keys are wrong for real multi-season data
- **Where:** `analytics/loaders/csv_loader.py:215-227` keys drivers by `driver_number`; `:163-178` keys races by `(race_name, season)`; `:149-161` keys tracks by name; `_seen_laps` (`:73`) is never reset between `load()` calls.
- **Problem:** (a) car numbers are reused across seasons and mid-season, so two different drivers with #1 collapse into one object; (b) two events with the same name in a season (or a name change) merge, and `round_number` collisions are not detected; (c) a track renovation changes `length_km`, but both configs map to one `Track`; (d) loading a second file with the same loader raises duplicate-lap errors because only `TelemetryLoader` resets its state (`telemetry_loader.py:44-46` does, the CSV loader does not).
- **Fix:** key drivers by `(season, number)` or by name+nationality, races by `(season, round_number)`, tracks by `(name, length_km, corners)`; reset `_seen_laps` at the start of `load()`.

### ISS-031 · P2 · Test code left inside a production module
- **Where:** `analytics/loaders/telemetry_loader.py:97-117` — `def test_loader_preserves_input_order_of_telemetry_samples(tmp_path)` calls undefined `make_lap` and is not inside a test file.
- **Problem:** dead, un-runnable code in a loader; it also asserts order preservation, whereas the actual test for that behaviour lives elsewhere. Signals copy-paste between test and source and would fail a lint/type gate.
- **Fix:** delete it; ensure the equivalent test exists in `tests/unit/test_telemetry_loader.py`.

### ISS-032 · P2 · `Lap.__eq__` compares lap time and makes laps unhashable
- **Where:** `app/models/lap.py:67-75`.
- **Problem:** two different laps with equal times compare equal (breaks `in` checks and de-duplication), and defining `__eq__` without `__hash__` sets `__hash__ = None`, so `Lap` cannot go in a `set`/dict key. The codebase already works around this (`run_pace_report.py:25-33` groups by `driver_id` explicitly).
- **Fix:** compare identity (`lap_id`) and define `__hash__ = hash(lap_id)`, or use a frozen dataclass and compare by key.

### ISS-033 · P2 · Sector analysis returns only three minima
- **Where:** `analytics/analysis/sector_analysis.py:17-25`.
- **Problem:** §8 promises sector performance (per-driver, per-lap, deltas, theoretical best). The implementation returns the fastest S1/S2/S3 across whatever laps are passed — no per-lap sector table, no sector deltas, no "ideal lap", no attribution of where a lap lost time.
- **Fix:** return a sector matrix + per-lap deltas to the session best + theoretical-best lap; this is also the natural input to deviation attribution (`ISS-003`).

### ISS-034 · P3 · Analyzers return untyped dicts and duplicate boilerplate
- **Where:** `analytics/analysis/base_analyzer.py:5-11`; all four concrete analyzers.
- **Problem:** `analyze() -> dict` means every consumer re-discovers keys by string (`analysis_service.py:20-22`); each analyzer repeats the empty-list special case; the service layer duplicates the same load-analyse-return body four times (`services/analysis_service.py:10-49`).
- **Fix:** typed result dataclasses, shared empty-result handling in the base class, one parameterised service (`IMP-013`).

---

## D. Machine learning & research method

### ISS-035 · P0 · Evaluation protocol cannot support the research claim
- **Where:** `analytics/prediction/expected_speed.py:80-91`.
- **Problem:** a **single** `GroupShuffleSplit(n_splits=1)` draw decides every reported metric. With 3–10 laps, one split can put the fastest lap in test and the slowest in train, moving MAE by tens of kph. There is no repeated CV, no fold dispersion, no leave-one-session-out, no seed sweep. For an academic claim ("how accurately can speed be predicted?") this is not defensible.
- **Evidence:** `n_splits=1`; `evaluate()` returns one `metrics` dict with no variance; `random_state=42` fixed but never varied.
- **Fix:** `GroupKFold(5)` + 3 seeds, report mean ± std, plus leave-one-session-out when ≥ 2 sessions exist (`IMP-007`). Report per-fold and per-sector.

### ISS-036 · P1 · The model is distance-only, so "context-aware" is not implemented
- **Where:** `expected_speed.py:77` — `X = distances.reshape(-1, 1)`.
- **Problem:** §5 defines `v̂(d) = f(d, x)` with contextual features `x`; the implementation has only `d`. Sector, local throttle/brake dynamics, tyre age, driver and session are absent. The headline research contribution is therefore missing from the code, and `H1` (`PLAN.md §5.1`) is untestable.
- **Fix:** Phase 3.1/3.4 — feature builder + ablation table (this is the experiment that makes the claim).

### ISS-037 · P1 · The baseline is a global constant, not an expected-speed baseline
- **Where:** `expected_speed.py:95-97` — `np.full(len(y_test), np.mean(y_train))`.
- **Problem:** comparing a distance-aware model to a single mean makes the model look excellent for trivial reasons; any curvature in the speed profile beats it. A fair baseline is the per-distance mean (or median) over reference laps — i.e. the "average lap" the field actually uses.
- **Fix:** rolling/quantile per-distance baseline over reference laps (`IMP-010`); report the improvement over *that*.

### ISS-038 · P2 · Metrics are pooled across samples, with no sector or distance-band breakdown
- **Where:** `expected_speed.py:117-124`.
- **Problem:** `r2_score`/MAE are computed over all test samples flattened, dominated by the high-sample-count regions (long straights at constant speed). The brief explicitly requires sector-specific error analysis (§10) and distance-based deviation analysis (§5). Neither exists.
- **Fix:** aggregate per lap and per sector; report MAE by sector and by distance band; show where the model is worst (that map is itself a research output).

### ISS-039 · P2 · No uncertainty quantification
- **Where:** `expected_speed.py` — point predictions only.
- **Problem:** §11 asks "how reliable was the prediction?" and `IMP-011` needs a confidence band to decide whether a deviation is significant. RandomForest can produce per-tree variance today; nothing does.
- **Fix:** per-tree prediction intervals (or quantile GBM) and a residual-based band on the deviation plot.

### ISS-040 · P2 · No cross-session or leave-one-session-out design
- **Where:** `expected_speed.py:80-91` — sessions are not modelled at all; `LapTelemetry.lap_id` is the only grouping key.
- **Problem:** §10 requires "testing across sessions when the dataset supports it"; §16 lists cross-session generalisation as a research extension. The data model cannot even express "which session did this lap come from".
- **Fix:** add `session_id` to the telemetry contract and implement LOSO as soon as ≥ 2 sessions are ingested.

---

## E. Tests, CI & quality gates

### ISS-041 · P0 · The test suite requires a live PostgreSQL for every test and cannot run locally as documented
- **Where:** `backend/tests/conftest.py:7-33` (old autouse fixture), `docs/development.md:42-47`.
- **Problem:** the old suite connected to Postgres for **every** test and raised during collection when `TEST_DATABASE_URL` was missing.
- **Fix:** completed on 2026-11-30. Unit tests never connect; integration tests are marked, opt-in, and skipped with a reason when unconfigured.

**Status:** ✅ **Fixed.** Unit suite runs with no database (verified against an unreachable URL). Integration tests require `ENVIRONMENT=test`, `TEST_DATABASE_URL`, `RUN_INTEGRATION_TESTS=1` and `--run-integration`; otherwise they skip with a clear reason.

### ISS-042 · P0 · "Test isolation" is illusory: the test engine uses the dev database URL
- **Where:** old `conftest.py:4` imported `engine` built from `DATABASE_URL`; `TEST_DATABASE_URL` was only string-checked.
- **Problem:** the suite validated a test database but connected to the development one; writes persisted with manual, order-dependent cleanup.
- **Fix:** completed on 2026-11-30. `resolve_database_url()` is shared by the app, Alembic and tests; integration cleanup only runs after a fail-closed identity validation.

**Status:** ⚠️ **Safety corrected, PostgreSQL execution pending.** The cleanup now requires `ALLOW_TEST_DB_RESET`, refuses production/development, refuses the `DATABASE_URL` database, enforces the `_test`/allowlist naming rule, verifies the application engine targets the validated database, and refuses pytest-xdist workers. Unit tests never touch it. The behaviour has **not** been executed against PostgreSQL yet.

### ISS-043 · P1 · Mock-based route/service tests hide exactly the defects the audit found
- **Where:** e.g. `tests/unit/test_driver_routes.py:18-45` (`MagicMock()` without `spec`/`autospec`), `test_lap_routes.py` (37 tests, 38 mocks), `test_lap_service.py` (13 tests, 48 mocks).
- **Problem:** a bare `MagicMock` auto-creates any attribute, so `service.update_driver(...)` succeeds even though `DriverService` has no such method (`ISS-012`). The tests assert that the mock was called, not that the system works, giving a false green. 48 mocks in one service test file means the service under test is barely exercised.
- **Fix:** `create_autospec(Service, instance=True)` (fails on missing attributes), at least one real-service integration test per endpoint, and reduce mocking to true boundaries (DB/network). `IMP-021`.

### ISS-044 · P2 · Duplicate, drifted test tree at the repository root
- **Where:** `tests/integration/test_{race,session,team,track}_routes_integration.py` vs `backend/tests/integration/…`.
- **Problem:** the root copies differ from the backend copies (hash comparison: all four `identical=False`), are not collected by `backend/pytest.ini`, and are not run by CI (`cd backend && pytest`). Two versions of the same test invite editing the wrong one.
- **Fix:** delete the root `tests/` directory; keep one suite under `backend/`.

### ISS-045 · P2 · CI validates only the backend test suite
- **Where:** `.github/workflows/tests.yml:10-62`.
- **Problem:** no linting (`ruff`), no type checking (`mypy`), no coverage, no frontend install/build/lint (there is no frontend to build, but CI would not notice once there is), no dependency caching, no `alembic check` for model drift, and the workflow installs unpinned dependencies from `requirements.txt`.
- **Fix:** matrix jobs: `lint`, `type`, `unit`, `integration` (Postgres service), `frontend-build`; cache pip and npm; enforce coverage threshold. `IMP-020`.

### ISS-046 · P2 · `pytest.ini` `env =` block is inert
- **Where:** `backend/pytest.ini:3-4` (uncommitted change) — `env = SQLALCHEMY_USE_PURE_PYTHON = 1`.
- **Problem:** the `env` ini option is provided by the `pytest-env` plugin, which is **not** installed or listed in `requirements.txt` (verified absent from `.venv`). Pytest emits "Unknown config option: env" and ignores it, so the setting silently does nothing — and the variable it sets (`SQLALCHEMY_USE_PURE_PYTHON`) is irrelevant anyway because pg8000 is pure Python.
- **Fix:** remove the block, or add `pytest-env` to a dev requirements file and use it for `TEST_DATABASE_URL`.

### ISS-047 · P3 · Empty test module and no frontend/ML end-to-end tests
- **Where:** `backend/tests/integration/test_api.py` (0 bytes); no tests for a prediction endpoint (none exists), no frontend tests.
- **Problem:** an empty file named `test_api.py` is a placeholder that looks like coverage; the integration surface described in `docs/api.md` has no test at all.
- **Fix:** delete or populate; add the Phase 5/6 smoke tests when the endpoints exist.

---

## F. Documentation, repository & operations

### ISS-048 · P1 · All four status documents contradict the code
- **Where:** `README.md` (§"Status: Early Stage", roadmap entirely unchecked, line 466), `docs/architecture.md:6` ("Nothing below is implemented yet"), `docs/api.md:6` ("FastAPI hasn't been introduced (Phase 3)"), `docs/development.md:47` ("tests are scaffolded but empty"), `:62` ("No application code has been written yet").
- **Problem:** the docs describe a repository that does not exist. There are 8 working route modules, 6 migrations, 70 test files and a full analytics package. A reader (or examiner) cannot tell what is real; a returning developer will rebuild things that exist.
- **Fix:** one canonical status section, updated per release; docs describe *current* behaviour plus a clearly separated "planned" section (`IMP-022`).

### ISS-049 · P1 · Empty files are committed as if they were implemented
- **Where:** `frontend/**` (19 files), `backend/Dockerfile`, `frontend/Dockerfile`, `scripts/import_data.py`, `scripts/seed_database.py`, `app/services/race_service.py`, `app/services/driver_service.py`, `analytics/analysis/tyre_analysis.py`, `tests/integration/test_api.py`.
- **Problem:** these are referenced by `Structure.md`, `docker-compose.yml` comments and the README as if they exist and work. An empty `Dockerfile` in particular will fail `docker build` with a confusing error rather than "not implemented".
- **Fix:** implement or delete; if kept as placeholders, put a single comment line (`# TODO(phase-5): …`) so their state is unambiguous.

### ISS-050 · P1 · Dataset is far too small for the ML task and is misdescribed as real
- **Where:** `backend/data/sample/sample_laps.csv` (header + **6** rows: 2 drivers × 3 laps); `sample_telemetry.csv` (header + **7** samples, covering only laps 1–2 of driver #1); `README.md:466` ("contains real lap data"), `:470` ("~50 rows").
- **Problem:** (a) the predictor needs ≥ 3 laps **with telemetry** (`expected_speed.py:35-36`) and there are 2, spread over 7 samples across a 5.891 km lap — no sensible resampling grid exists; (b) sector times sum *exactly* to lap time (e.g. 29.5+31.0+29.5 = 90.000), which is not what real telemetry looks like; (c) 310 kph at 100 % throttle with 3 samples per kilometre is synthetic. Calling this "real lap data" is a research-integrity problem, not just a docs typo.
- **Fix:** label fixtures as synthetic; ingest one real session via FastF1 with licence notes; never run an experiment on the fixture and report it.

### ISS-051 · P2 · No runnable container setup despite compose, Dockerfiles and docs claiming one
- **Where:** `docker-compose.yml:40-74` (backend/frontend services commented out), both Dockerfiles 0 bytes, `docs/development.md:36-40` documents `docker compose up -d` for infra only.
- **Problem:** the stack cannot be brought up as an application; `Structure.md:154` even lists a `deploy.yml` that does not exist.
- **Fix:** multi-stage Dockerfiles + a compose profile (Phase 7.4); or delete the Docker claims until then.

### ISS-052 · P2 · Two divergent `.env.example` files
- **Where:** `.env.example` (root) vs `backend/.env.example`.
- **Problem:** the backend copy adds `?sslmode=require` to a **localhost** URL (which pg8000 will act on, and which `connection_args.py` also toggles by environment), documents the production SECRET_KEY behaviour that does not exist (`ISS-022`), and omits `API_HOST` from the root copy's consumer. Two sources of truth for the same configuration.
- **Fix:** one root example, one parser, no duplicated file; document which variables the code actually reads.

### ISS-053 · P2 · Repository hygiene: mid-RTF branch, uncommitted work, vendored environments
- **Where:** branch `seed-script` (not `main`), 4 modified + 1 untracked file, `.venv/` and `backend/.venv-ml/` inside the project (git-ignored but OneDrive-synced), `.pytest_cache/` present, stale branches `phase1-cleanup`, `neon-ssl`.
- **Problem:** the audited working tree is not what `main` says; a reviewer cloning `main` gets different code. Two virtualenvs inside a OneDrive folder also slow sync and can corrupt packages mid-write.
- **Fix:** finish and merge `seed-script`, delete merged branches, move venvs outside OneDrive (or use `uv`), remove caches.

### ISS-054 · P2 · Duplicate directory structure (`data/`, `scripts/`, `tests/`) with the real ones under `backend/`
- **Where:** root `data/{raw,processed,sample}` (empty), root `scripts/{import_data,seed_database}.py` (empty) vs `backend/data/sample/*.csv`, `backend/scripts/{seed_historic_data,run_pace_report}.py`, `backend/tests/`.
- **Problem:** `Structure.md` documents the root locations; the code uses the backend ones. New contributors will write to the wrong place; `.gitignore` has special cases for `**/data/raw/*` because of this duplication.
- **Fix:** pick one root (recommend: keep data at repo root, scripts in `backend/scripts` or a top-level `scripts/`) and update `Structure.md`; delete the empty mirrors.

### ISS-055 · P2 · Dependency management is unpinned and omits the tooling the repo assumes
- **Where:** `backend/requirements.txt` (`numpy>=2.2`, `fastapi>=0.141`, …), no `pyproject.toml`, no lockfile, no dev-requirements.
- **Problem:** no reproducible install; a fresh environment can resolve to different versions than the audited one. Missing: `pytest-env` (used by `pytest.ini`), `ruff`, `mypy`, `pytest-cov`, `pandas` (docs claim it), `pyarrow`/`fastf1` (needed by the plan). `plotly` is a *server-side* dependency even though the frontend is supposed to render charts — that choice should be deliberate.
- **Fix:** `pyproject.toml` with pinned ranges + lockfile (`uv.lock`/`pip-tools`), split runtime/dev groups, and remove unused heavy deps from the API image (`IMP-027`).

### ISS-056 · P3 · Write endpoints are unauthenticated and upload limits are undefined
- **Where:** all `POST/PUT/DELETE` routes; CORS allows credentials; no auth dependency anywhere.
- **Problem:** by design authentication is deferred (§16 "defer unnecessary auth"), but there is not even a plan for it, and any future CSV/telemetry upload will need size/type limits. Note this as a conscious risk rather than a silent gap.
- **Fix:** document the deferral and the intended boundary (API key for writes, max upload size, MIME allow-list) in `docs/architecture.md`; add limits when upload lands.

---

## Appendix — probes performed (reproducible)

| Probe | Result |
|---|---|
| `python -c "import app.main"` | imports; prints three settings lines (`ISS-022`) |
| `GET /health` | 200 `{"status":"ok"}` |
| `GET /openapi.json` | 200 (FastAPI 0.141 / Python 3.14) |
| `GET /health/ready` (Postgres down) | **200** `{"status":"ready","database":"unhealthy"}` (`ISS-015`) |
| `GET /api/v1/analysis/pace` | 200 `{fastest_lap_seconds: 87.5, average_lap_seconds: 89.567, laps_analyzed: 6}` — works, but from the bundled CSV only (`ISS-004`) |
| `readiness_check.__annotations__` | `NameError: name 'Session' is not defined` (`ISS-014`) |
| `pytest` | not runnable here: no Postgres on 5432, sandbox blocks temp files, and `conftest` raises without `TEST_DATABASE_URL` (`ISS-041`) |
| Data files | 6 lap rows, 7 telemetry samples (`ISS-050`) |
| Frontend | 19 files, all 0 bytes (`ISS-001`) |
