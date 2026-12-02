# Database Contract Task — Nullable Lap Sectors

**Status:** Proposed / not started
**Related issues:** `ISS-017` (LapResponse/LapCreate/ORM disagree), `ISS-018` (migration drift)
**Explicitly not part of:** `ISS-012` (PUT endpoints), `ISS-041`/`ISS-042` (test harness)
**Decision owner:** project owner
**Rule:** this task is the only place where the lap-sector nullability contract may change. Do not fold it into endpoint work or the test-harness rebuild.

---

## 1. Why this is a separate task

`ISS-012` needed `LapResponse` to serialise rows that the ORM considers nullable, otherwise `PUT /laps/{id}` and `GET /laps/{id}` return 500 for such rows. That schema change was correct for the endpoint, but it exposed a pre-existing three-way disagreement between the ORM, the create schema and the migrated database.

Resolving it requires a product decision plus a database migration, a seeder change, a create-schema change and a stale-test update. That is a different change surface from endpoint semantics, and mixing them would turn a narrow fix into an uncontrolled refactor.

---

## 2. Current conflicting states

| Layer | Current state | File |
|---|---|---|
| ORM | `sector_*_time_seconds` nullable; CHECK `> 0 OR IS NULL` | `backend/app/database/models/lap.py:47-60, 84-94` |
| Alembic migration | `sector_*` `NOT NULL`; CHECK `> 0` only | `backend/alembic/versions/20fac4daafab_create_laps_table.py:31-38` |
| `LapCreate` | sectors required, `> 0` | `backend/app/schemas/lap.py:15-17` |
| `LapUpdate` | sectors optional; explicit `null` clears | `backend/app/schemas/lap.py:38-40` |
| `LapResponse` | sectors `float \| None` | `backend/app/schemas/lap.py:65-67` |
| Seeder | writes `None` for missing/non-positive sectors | `backend/scripts/seed_historic_data.py:292-294` |
| Test | `test_lap_columns_are_non_nullable` asserts every column is `NOT NULL` and **fails** | `backend/tests/unit/test_database_lap.py:40-42` |

Consequence today: on a migrated PostgreSQL database, the seeder fails on NULL sectors and `PUT /laps/{id}` with `{"sector_1_time_seconds": null}` fails at commit (500). On SQLite/in-memory, both succeed because the schema is created from the ORM.

---

## 3. Decision required

### Option A — sectors are nullable (matches current ORM, seeder and response)

- Add a new Alembic revision after `20fac4daafab`:
  - `ALTER TABLE laps ALTER COLUMN sector_1_time_seconds DROP NOT NULL` (×3);
  - drop/recreate the three CHECK constraints as `> 0 OR ... IS NULL`.
- Set `LapCreate.sector_*` to `float | None` **or** explicitly document that null sectors are import-only (recommended if the API should not create partial laps).
- Update `test_lap_columns_are_non_nullable` to assert the intended nullability per column.
- Seeder unchanged.
- `LapResponse` unchanged (already nullable).
- Document the invariant: a lap may have 0–3 sector times; `lap_time_seconds` remains required.

### Option B — sectors are non-nullable (revert the in-flight ORM change)

- Revert `models/lap.py` to nullable=False and strict CHECKs.
- Revert `LapResponse` sectors to `float`; reject `null` sector updates at the schema/service layer.
- Seeder must skip rows without sectors (or fail the import) instead of writing NULL.
- `LapCreate` unchanged.
- `test_lap_columns_are_non_nullable` returns green.
- `ISS-012`'s "clear a sector" behaviour is withdrawn and documented.

**Recommendation:** Option A if partial real-world telemetry (missing sector splits) is expected; Option B if the project only supports complete laps and wants the API contract simple. Do not decide by convenience — the seeder and FastAPI response contract already lean to A.

---

## 4. Scope (only after a decision)

1. One new Alembic revision (no edits to existing revisions).
2. Model / schema adjustments required by the chosen option.
3. Seeder behaviour aligned with the chosen option.
4. Update `test_lap_columns_are_non_nullable` and add a migration round-trip test (`upgrade head`, assert nullability, `downgrade -1`, re-upgrade).
5. Documentation: `docs/api.md` lap section; note import-only nulls if applicable.
6. `alembic check` in CI (`IMP-004`) so future drift fails the build.

## 5. Non-goals

- No telemetry tables, no new indexes, no API refactor.
- No changes to `ISS-012` routes/services beyond the schema nullability already shipped.
- No changes to the test harness (`ISS-041`/`ISS-042`).
- No edits to the four pre-existing in-flight files beyond a deliberate revert under Option B (owner approval required).

## 6. Acceptance criteria

- `alembic upgrade head` on an empty PostgreSQL database produces a schema matching `Base.metadata` (verified with `alembic check`).
- The seeder succeeds against that schema for rows with and without sectors (Option A) or skips/fails deterministically (Option B).
- `PUT /laps/{id}` behaviour matches the documented contract: null clears (A) or is rejected 422 (B).
- `GET /laps/{id}` serialises the stored state without 500.
- `pytest` has no failing test caused by the lap contract.
- No other table or endpoint changes.

## 7. Ordering

1. Finish `ISS-041`/`ISS-042` (unit/integration harness) so PostgreSQL can be exercised.
2. Decide Option A or B.
3. Execute this task with a single focused change set.
4. Re-run PostgreSQL integration tests, then close `ISS-012` after its own PG verification.
