# RacePulse 2.0 — Forward Plan

**Audit date:** 2026-11-30
**Repository state:** branch `seed-script`, HEAD `30fb376`, 4 modified files + 1 untracked test (uncommitted)
**Scope of inspection:** every tracked source, test, doc, config, dataset and script outside `.venv*`, `node_modules`, `.git` (≈120 source/doc files, 2 962 LOC backend source, 6 697 LOC tests)
**Companion documents:** [`ISSUES.md`](ISSUES.md) (defects, numbered `ISS-xxx`) · [`IMPROVEMENTS.md`](IMPROVEMENTS.md) (opportunities, numbered `IMP-xxx`)

> **Note on the requested "planner skill":** no `planner` skill is registered in this session (the skill lookup returned *unknown*). This plan therefore follows the same structured format a planning skill would produce: current-state scorecard → gap matrix → phased roadmap with acceptance criteria → research protocol → risks → immediate actions.

---

## 1. Where the project actually stands

RacePulse is **further along on scaffolding and further behind on product than its own README suggests**. The backend is a real, coherent, layered FastAPI service: domain objects (`app/models`), SQLAlchemy models + Alembic migrations, repository/service/route layers for Track, Race, Driver, Team, Session and Lap, a Pydantic schema per resource, a CSV analytics pipeline (`analytics/loaders → processing → analysis`), and a well-written seed script. Roughly 3 000 lines of backend source and 6 700 lines of tests exist, and the core read paths really work (verified: `/api/v1/analysis/pace` returns 200 with computed numbers; app imports and serves OpenAPI).

Against the RacePulse 2.0 vision, however, **three of the five pillars do not exist in executable form**, and the one that is research-critical (expected-speed prediction) is an orphaned module:

- The **entire frontend is 19 empty 0-byte files**, including `package.json` and `tsconfig.json`. There is no Next.js application, no dashboard, no charts, no API client.
- `ExpectedSpeedPredictor` is referenced **only by its own unit test** — no service, route, script or page calls it.
- There is **no deviation analysis** anywhere: no Δv, no interval detection, no sector attribution, no repeated-deviation score.
- There is **no live/replay/WebSocket** code; Redis is declared in compose and settings but never used.
- The bundled dataset is **6 synthetic lap rows and 7 telemetry samples**, which cannot satisfy the predictor's own `≥ 3 laps` precondition. The README describes it as "real lap data… (~50 rows)".

So the honest status is: **a solid backend shell + a promising analytics core, with the research contribution and the application both still to be built.** That is a good position for a 12-week plan — provided the next weeks are spent on the research path, not on more CRUD.

### 1.1 Pillar scorecard

| Vision pillar | Code that exists | Status | Confidence that it works end-to-end |
|---|---|---|---|
| 1 · Telemetry Intelligence (collect, validate, clean, sync, process) | CSV loader, telemetry loader, cleaner, transformer, resampler | **Partial (~35 %)** | Yes for the sample file; no real dataset, no persistence |
| 2 · Performance Analytics (lap, sector, speed, consistency) | 4 analyzers + 4 hard-coded API endpoints | **Partial (~45 %)** | Yes, but always over the same bundled CSV, never over the DB |
| 3 · Expected-Speed Prediction | `expected_speed.py` (LR + RF + baseline, group split) | **Skeleton (~20 %)** | Unit-tested on synthetic arrays only; unreachable from API |
| 4 · Performance Deviation Analysis | — | **Absent (0 %)** | — |
| 5 · Real-Time Intelligence (replay → live) | — (Redis only declared) | **Absent (0 %)** | — |
| Application / UX (6 app areas) | 19 empty files | **Absent (0 %)** | — |
| Data foundation (real ingestion, storage, versioning) | 2 sample CSVs; no telemetry table | **Minimal (~15 %)** | Historical only, in-memory |
| Engineering hygiene (tests, CI, Docker, docs) | 70+ test files, 1 CI job, 2 empty Dockerfiles | **Uneven (~35 %)** | Suite cannot run without a live DB; docs contradict code |

### 1.2 What is genuinely good and should be protected

1. **Layer boundaries are real.** Routes → services → repositories → models, with schemas kept separate. Do not "simplify" this away; fix the holes instead (`ISS-012`, `ISS-013`).
2. **The analytics engine is framework-free.** `analytics/` imports nothing from FastAPI or the DB. That is exactly the property needed for a shared historical/live engine — preserve it and formalise the boundary.
3. **`seed_historic_data.py` is high quality.** Dry-run-by-default, transaction rollback, refusal to write to localhost without `--allow-local`, per-row skip accounting, no invented values. This is the quality bar for the rest of the ingest layer.
4. **The test volume is real** (≈6 700 LOC, 70 files) even if much of it asserts mocks. The intent and structure are there; it needs a harness and a stricter style, not a rewrite (`ISS-036`, `ISS-037`, `IMP-021`).
5. **The database schema has thought behind it** (CHECK constraints, unique `(session, driver, lap_number)`, enum-validated session types) — extend it, don't replace it.

---

## 2. Vision → repository gap matrix

| Vision requirement (§ of the brief) | Required artefact | Current state | Gap to close |
|---|---|---|---|
| §8 Historical ingestion (FastF1, public datasets, user CSV) | `FastF1Adapter`, `CsvAdapter`, dataset registry | Only flat CSV, no FastF1 | Build adapter + caching + licence guard (`IMP-002`) |
| §8 Select event/circuit/session/driver/lap | Query API over the DB | `GET /analysis/*` ignores DB and params | Rebuild analysis API on repositories (`ISS-004`) |
| §9 Live telemetry via replay first | Replay engine, WS channel, incremental state | None | Phase 6 (`IMP-018`) |
| §10 Expected-speed prediction, 4 model families, group validation | Dataset builder, CV protocol, registry, metrics API | 3 models, 1 split, orphaned module | Phase 3 (`ISS-035`, `IMP-007`) |
| §10 Lap-grouped validation | `GroupKFold` + leave-one-session-out | Single `GroupShuffleSplit` | Phase 3 (`IMP-007`) |
| §11 Deviation analysis and evidence-based explanations | Deviation engine + interval/sector attribution | None | Phase 4 (`ISS-003`, `IMP-009`) |
| §12 Six app areas | Next.js pages, Plotly traces, prediction lab | 0 bytes | Phase 5 (`ISS-001`, `IMP-017`) |
| §13 Stack (FastAPI, PG, SQLAlchemy, Alembic, Next, TS, Tailwind, Plotly, WS, Docker) | Working dev stack | Backend only; Docker empty | Phases 0, 5, 7 |
| §16 Essential tier (all 8 items) | Level-1 mini-project | 3 of 8 partially done | Phases 1–5 |
| §16 Important extension (replay, WS, incrementality) | Level-2 portfolio | 0 of 5 | Phases 6–7 |
| §16 Research extension (anomaly, explainability, cross-session) | Level-3 paper | 0 of 4 | Phase 8 / post-course |

---

## 3. Planning principles

These come straight from the vision and are used to arbitrate every decision below.

1. **Research first, platform second.** A number in a peer-reviewed table beats a fourth CRUD endpoint. Any week that adds no evidence for the research question is a week that must be justified.
2. **One engine, two feeders.** Historical and live data enter through separate adapters and converge on the same `analytics/` processing + prediction code. No `live_*` fork of the analytics.
3. **Level 1 before Level 2.** Per §20: a working historical analytics + prediction + deviation + dashboard beats a half-built streaming stack.
4. **Reproducibility is a feature.** Every reported metric must be re-derivable from a dataset hash + config hash + code commit.
5. **Never claim what the data cannot support.** No "real F1 telemetry" claims for synthetic samples; no "performance improvement" claims for prediction deviations.
6. **Fix the paved road before adding lanes.** P0 defects (`ISS-001`, `ISS-012`, `ISS-035`, `ISS-041`) are prerequisites, not cleanup.

---

## 4. The plan

Assumes ~12 weeks at ~15–20 h/week, one developer, 8 GB RAM laptop. Weeks are targets, not promises. Each phase has a *gate*: do not start the next phase until the gate is met (or consciously descope).

### Phase 0 — Truth & unblocking (Week 0, ~2–3 days)

**Objective:** make the repo's stated state match reality and unblock the loop (edit → run → test → commit).

| # | Task | Closes |
|---|---|---|
| 0.1 | Rewrite `README.md`, `docs/development.md`, `docs/api.md`, `docs/architecture.md` to describe the code that exists, with an explicit "Status: what works / what doesn't" table. Delete the "no application code" claims. | `ISS-043` |
| 0.2 | Fix the 4 broken `PUT` endpoints by adding `update_*` methods (or delete the routes until implemented — prefer adding). | `ISS-012` |
| 0.3 | Make the test harness honest: split unit vs integration, use `TEST_DATABASE_URL` for the engine, override `get_db`, or fall back to SQLite for unit runs. Ensure `pytest` works with **no** Postgres for unit tests. | `ISS-036`, `ISS-041` |
| 0.4 | Commit or discard the in-flight `seed-script` work; merge to `main`; delete stale branches after merge. | `ISS-047` |
| 0.5 | Add `pyproject.toml` with `ruff` + `mypy` + pytest config; add both to CI. | `ISS-039`, `IMP-027` |
| 0.6 | Correct the dataset provenance claims and replace the sample with either (a) clearly labelled synthetic fixtures or (b) a real FastF1 extract with licence notes. | `ISS-044` |
| 0.7 | Fill or delete every empty placeholder file (frontend, Dockerfiles, `scripts/*`, `tyre_analysis.py`, `test_api.py`). Empty files are worse than absent files. | `ISS-042` |

**Gate 0:** `pytest` green on a machine with no database; `ruff check` clean; docs describe reality; CI green on `main`.

---

### Phase 1 — Data foundation (Weeks 1–2)

**Objective:** a real, persisted, inspectable telemetry dataset that both the ML and the UI can consume.

| # | Task | Closes |
|---|---|---|
| 1.1 | Define the canonical telemetry contract (`TelemetrySample`, `LapTelemetry`, `SessionContext`) in one module shared by loaders, analytics and API. Add `session_telemetry` storage. | `ISS-008` |
| 1.2 | New Alembic migration: `telemetry_samples` (lap_id FK, distance_m, speed/throttle/brake/gear/rpm, sample_ts), indexes on `(lap_id, distance_m)`; add `laps.tyre_compound`, `laps.stint_id`, `laps.is_valid`, `sessions.weather`, `sessions.track_temp_c`. Also reconcile the existing `laps` NOT NULL/NULL drift. | `ISS-018`, `ISS-011`, `ISS-010` |
| 1.3 | `FastF1Adapter`: load one session, cache raw parquet per event, map channels to the contract, record which channels were actually present. Guard on licence/attribution. | `ISS-005` |
| 1.4 | Data-quality report: per-lap coverage (sample count, distance span, gaps), channel availability, duplicate/out-of-range counts, exposed as `GET /api/v1/sessions/{id}/quality`. | `ISS-027`, `IMP-005` |
| 1.5 | Ingestion CLI: `python -m backend.cli ingest --season 2024 --round 10 --session RACE` (uses the existing seed script's safety patterns). | `ISS-005` |
| 1.6 | Dataset versioning: SHA-256 manifest per ingested session + `dataset_version` column, so an experiment can name its data. | `IMP-025` |

**Gate 1:** ≥ 1 real session with ≥ 3 drivers × ≥ 5 clean laps × ≥ 1 Hz telemetry on disk and in Postgres, with a quality report that names missing channels. ML dataset builder can produce `(distance_pct, speed, context)` tensors from the DB alone.

---

### Phase 2 — Analytics engine v1 (Weeks 3–4)

**Objective:** turn the framework-free analytics library into the single source of numerical truth, driven by DB-selected sessions instead of a hard-coded CSV.

| # | Task | Closes |
|---|---|---|
| 2.1 | Lap validity filter: pit-in/out, out-lap, in-lap, safety-car/VSC (if available), track-limit/delete flags → `is_valid`; all pace/consistency statistics computed over valid laps only. | `ISS-027` |
| 2.2 | Standard alignment: clean → validate → `searchsorted`-based resample to a fixed grid (e.g. 5 m or 1 % distance) → common frame. One function used by charts, ML and deviation. | `ISS-028`, `ISS-029` |
| 2.3 | Numeric hardening: NaN/inf policy at ingestion, explicit duplicate-distance aggregation, tolerant track-length bounds (allow ≤ 1 % overshoot, warn). | `ISS-030`, `ISS-031` |
| 2.4 | Rebuild analysis API on repositories: `/sessions/{id}/pace`, `/sessions/{id}/consistency`, `/laps/{id}/trace`, `/sessions/{id}/compare?laps=…` with driver/lap/sector filters. Delete the CSV-path duplication. | `ISS-004`, `ISS-024` |
| 2.5 | Typed results: dataclasses/TypedDict per analysis, serialised by Pydantic; no more `dict`-of-anything. | `IMP-013` |
| 2.6 | Fix identity bugs in loaders (driver by `(season, number)`, race by `(season, round)`, track by `(name, config)`). | `ISS-032` |
| 2.7 | Delete the leftover test function inside `telemetry_loader.py`; move it to the test file. | `ISS-033` |

**Gate 2:** every analytics endpoint takes session/lap identifiers, reads Postgres, returns typed payloads, and returns the *same numbers* as a hand-checked notebook on the real session (documented in `docs/validation.md`).

---

### Phase 3 — Expected-speed prediction (Weeks 5–7) — **research core #1**

**Objective:** a defensible, reproducible expected-speed model with a validated evaluation protocol and an API.

| # | Task | Closes |
|---|---|---|
| 3.1 | Dataset builder: for a `(session, driver, laps)` reference set, emit `X = [distance_pct, sector, speed_lag, throttle_lag, brake_lag, tyre_age, …]`, `y = speed`, `groups = lap_id`. | `ISS-026` |
| 3.2 | Evaluation protocol: `GroupKFold(n_splits=5)` by lap + `LeaveOneSessionOut` when ≥ 2 sessions; report mean ± std across folds, not one split. | `ISS-035`, `IMP-007` |
| 3.3 | Models: per-distance mean baseline (quantile/rolling mean over reference laps), linear, RandomForest, HistGradientBoosting. Report MAE/RMSE/R² overall, **per sector**, and per distance band. | `ISS-035` |
| 3.4 | Feature ablation: distance-only vs +sector vs +driver inputs vs +tyre/context. This *is* the "context-aware" claim; without the table the claim is unsupported. | `ISS-026` |
| 3.5 | Model registry: `joblib` artefact + JSON manifest (commit, dataset hash, features, hyper-params, metrics, fold assignment). `GET /models`, `POST /models/{id}/predict`. | `ISS-009`, `IMP-003` |
| 3.6 | Wire into the API: `POST /api/v1/prediction/evaluate`, `GET /api/v1/laps/{id}/expected-speed`. | `ISS-002` |
| 3.7 | Notebook/report: `docs/research/expected-speed.md` with the experiment table, plots, and threats to validity. | `IMP-028` |

**Gate 3:** a table of ≥ 4 models × ≥ 2 feature sets × ≥ 1 session, produced by a command that takes a dataset hash, with fold-level dispersion reported, plus a prediction endpoint returning actual vs expected series for a chosen lap.

---

### Phase 4 — Performance deviation analysis (Week 8) — **research core #2**

**Objective:** turn `Δv = v_actual − v_expected` into evidence, not a chart.

| # | Task | Closes |
|---|---|---|
| 4.1 | Deviation engine: compute Δv on the aligned grid; segment into contiguous intervals where `\|Δv\| > τ` (τ from residual distribution, e.g. 95th percentile of training residuals); output interval start/end distance, mean/peak Δv, sector attribution. | `ISS-003` |
| 4.2 | Repeated-deviation score: for each interval, how many other laps in the reference set show the same sign/magnitude band → distinguishes isolated from persistent deviation. | `ISS-003` |
| 4.3 | Context join: at each interval, report throttle/brake/gear/RPM behaviour and the prediction's local uncertainty. | `IMP-009`, `IMP-011` |
| 4.4 | Evidence object + API: `GET /laps/{id}/deviation` returning intervals, magnitudes, sector, repetition, uncertainty, and a templated (non-LLM) explanation string. | `ISS-003` |
| 4.5 | Statistical guardrail: bootstrap CI on mean Δv per interval; document that deviation ≠ performance improvement (the brief's §6 distinction). | `IMP-009` |

**Gate 4:** for a held-out lap, the system outputs ≥ 1 interval with distance bounds, Δv, sector, repetition count, uncertainty, and a caveat sentence. Manually spot-check 3 intervals against the raw traces.

---

### Phase 5 — Application: frontend foundation + Level-1 UI (Week 9)

**Objective:** a real Next.js app that exercises Phases 2–4.

| # | Task | Closes |
|---|---|---|
| 5.1 | Scaffold a genuine Next.js 15 + TS + Tailwind app (`package.json`, `tsconfig.json`, lockfile, lint config, `npm run build` in CI). | `ISS-001`, `IMP-017` |
| 5.2 | Typed API client generated from OpenAPI (`openapi-typescript` or similar) + TanStack Query; error/loading/empty states. | `IMP-017` |
| 5.3 | Pages: Overview (session summary, quality), Telemetry Explorer (speed/throttle/brake/gear, lap picker, lap-vs-lap), Prediction Lab (run evaluation, show metrics table + actual-vs-expected), Performance Intelligence (deviation intervals + evidence), Data & Models (datasets, runs, artefacts). | `ISS-001` |
| 5.4 | Charting: Plotly.js traces with shared distance axis, brushed interval selection, colour-blind-safe palette, unit toggle. | `IMP-023` |
| 5.5 | Real end-to-end smoke test (Playwright optional): load session → open lap → run prediction → see deviation. | `IMP-020` |

**Gate 5:** `npm run build` clean in CI; the five pages render live API data for the real session; a reviewer can complete the §18 user journey without touching the API docs.

---

### Phase 6 — Replay-based real-time (Weeks 10–11)

**Objective:** the Level-2 differentiator, built the way the brief prescribes: replay first, provider later.

| # | Task | Closes |
|---|---|---|
| 6.1 | Replay engine: async generator over a stored lap's samples, timestamp-ordered, configurable speed multiplier, pause/seek. | `ISS-006` |
| 6.2 | Incremental state: per-session ring buffer + rolling features; **reuse** the Phase 2 resampler and Phase 3 model, no fork. | `ISS-006` |
| 6.3 | WebSocket endpoint `/ws/sessions/{id}/live` with JSON frames (`sample`, `state`, `prediction`, `health`), reconnect/backoff in the client, backpressure policy. | `ISS-006` |
| 6.4 | Live Telemetry Center page: status, connection health, current lap, live traces, prediction/deviation updates. | `ISS-001` |
| 6.5 | Latency instrumentation: p50/p95 sample→render and sample→prediction, displayed in the UI. | `IMP-018` |
| 6.6 | Persistence on session end: replayed session becomes a normal historical session (the "same engine" claim). | `ISS-008` |

**Gate 6:** a recorded demo where a replay drives live charts + predictions, connection health is visible, and the finished replay is browsable in the Historical Explorer.

---

### Phase 7 — Validation, reproducibility, presentation (Week 12)

| # | Task | Closes |
|---|---|---|
| 7.1 | Reproduce every reported number from a clean checkout via one command (`make reproduce` / `python -m backend.cli reproduce`). | `IMP-026` |
| 7.2 | `docs/research/` final report: literature positioning, protocol, results tables, ablations, threats to validity, limitations (especially "deviation ≠ improvement"). | `IMP-028` |
| 7.3 | Demo script + 10-minute walkthrough; screenshots; architecture diagram that matches the code. | `ISS-043` |
| 7.4 | Docker: real multi-stage Dockerfiles + compose profile for the full stack. | `ISS-045` |
| 7.5 | Coverage + quality gate (ruff, mypy, pytest-cov) enforced in CI. | `ISS-039` |
| 7.6 | Descope log: what was deliberately cut and why (protects the grade). | — |

**Gate 7 (Level 1 done):** historical analytics + prediction + deviation + dashboard, tested, documented, reproducible, demoable.

---

## 5. Research protocol (the academic core)

**Question:** *How accurately can vehicle speed be predicted at different positions along a circuit using historical telemetry from comparable laps, and do deviations between predicted and actual speed provide meaningful, repeatable insight into vehicle performance?*

### 5.1 Hypotheses

- **H1** Context features (sector, local throttle/brake history, tyre age) reduce expected-speed MAE versus distance-only models, evaluated with lap-grouped CV.
- **H2** Boosted-tree models outperform linear and mean baselines on MAE/RMSE, but the margin is heterogeneous across sectors.
- **H3** A meaningful share of large deviations is *repeated* across laps (same circuit region, same sign), and repeated deviations are more informative than isolated ones.
- **H4** Cross-session performance degrades gracefully (quantify the degradation rather than claiming generalisation).

### 5.2 Experiments

| ID | Experiment | Design | Primary metric | Artefact |
|---|---|---|---|---|
| E1 | Model comparison | 4 models × distance-only features; GroupKFold(5) by lap; 3 seeds | MAE (kph), RMSE, R² | `metrics_e1.csv` |
| E2 | Context ablation | distance → +sector → +local dynamics → +tyre/context; same folds | ΔMAE vs E1, per sector | `metrics_e2.csv` |
| E3 | Validation-protocol sensitivity | random split vs GroupKFold vs leave-one-session-out (show leakage inflation) | MAE gap | `metrics_e3.csv` |
| E4 | Deviation analysis | held-out laps; interval detection; repetition score; manual adjudication of 20 intervals | precision of "meaningful" intervals | `deviations_e4.json` |
| E5 | Cross-session transfer | train session A, test session B (same circuit, different year/conditions) | MAE, degradation ratio | `metrics_e5.csv` |

### 5.3 Validity threats to state explicitly

1. **Synthetic sample data** — every result must name its real dataset; no results from the bundled fixture.
2. **Channel availability** — FastF1 exposes different channels per session; report coverage per channel, never impute silently.
3. **Autocorrelation** — samples within a lap are correlated; pooled R² overstates fit. Prefer per-lap aggregation and report fold dispersion (`ISS-035`).
4. **Leakage** — the current single random-ish group split is one draw; repeated grouped CV is mandatory (`IMP-007`).
5. **Causality** — deviation is not performance improvement (§6 of the brief). The UI and report must carry the caveat.
6. **Selection** — reference laps must be comparable (same driver/compound/conditions), otherwise "expected" means "average of incomparable things" (`ISS-027`).

---

## 6. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Scope creep into live/provider integration before Level 1 | High | High | Gate discipline; Phase 6 only after Gate 5 |
| FastF1 licence/terms restrict redistribution | Medium | Medium | Keep raw data out of the repo; adapter + download instructions (`IMP-002`) |
| 8 GB laptop struggles with full-session telemetry | Medium | Medium | Downsample to fixed grid; cache parquet; avoid `n_jobs=-1` during dev; cap laps per experiment |
| Data too sparse for per-sector claims | Medium | High | Report coverage; restrict claims to well-covered sectors; use distance bands as fallback |
| Test harness remains unrunnable → regressions | High | High | Phase 0 gate: unit tests must run DB-free |
| Frontend becomes the time sink | High | Medium | Generate client from OpenAPI; 5 pages max; no component library rabbit hole |
| Documentation drift recurs | High | Low | Single status page; CI check that README status section is updated with each release tag |
| Reviewer asks "what is novel?" | Medium | High | Lead with E2 + E4 (context ablation + repeated deviation), not "we used RandomForest" |

---

## 7. Definition of done

**Level 1 — mini-project (must):** import a real session · select driver/lap · view speed + throttle/brake/gear · sector and consistency analytics over valid laps · train + evaluate expected-speed models with lap-grouped CV · actual-vs-expected chart · deviation intervals with sector attribution and repetition · working dashboard · tests + docs + reproducible run.

**Level 2 — portfolio (should):** all of Level 1 · replay streaming over WebSocket · incremental predictions · connection health · latency numbers · Docker one-command run · CI with lint/type/test/build gates.

**Level 3 — research (could):** all of Level 1 · literature review with an explicit gap statement · real multi-session dataset · E1–E5 executed · statistical comparisons with dispersion · threats-to-validity section · paper draft.

Publication is **not** implied by any of the above; it depends on E2/E4 producing a defensible, non-trivial result.

---

## 8. Immediate next 10 actions (in order)

1. Fix the four broken `PUT` endpoints (`ISS-012`) — small, high-signal.
2. Split the test harness so `pytest` runs without Postgres; wire `TEST_DATABASE_URL` (`ISS-036`, `ISS-041`).
3. Add `pyproject.toml` + ruff + mypy + coverage; extend CI (`ISS-039`).
4. Rewrite the four status docs to match reality (`ISS-043`).
5. Commit/merge the `seed-script` work; clean branches (`ISS-047`).
6. Decide the real dataset: FastF1 season/round/session (needs a licence check) and write it down.
7. Add the telemetry table + context columns + Alembic migration (`ISS-018`, `ISS-011`).
8. Build the dataset builder + GroupKFold comparison on **real** data; produce `metrics_e1.csv` (`ISS-035`).
9. Scaffold the Next.js app and get one real page (Telemetry Explorer) reading a real endpoint end-to-end.
10. Write the deviation engine spec (threshold rule, interval definition, repetition score) *before* coding it (`ISS-003`).

---

## 9. Decisions needed from you

1. **Dataset policy:** FastF1-extracted F1 sessions (fast, rich, licence-sensitive) vs a public non-F1 telemetry dataset (safer licensing, less context) vs user-uploaded CSV only. This determines Phases 1–3.
2. **Scope of "context-aware":** do you want driver-behaviour context (throttle/brake history) only, or also session/vehicle context (tyre, fuel, weather)? The latter needs schema work and may not be available per sample.
3. **Live source:** replay-only for the submission (recommended), or is a real provider integration required by the rubric?
4. **Auth:** defer entirely (recommended for a solo mini-project) or add a minimal API key for write endpoints?
5. **Frontend ambition:** five focused pages (recommended) or the full six-area product shell?
6. **Submission artefact:** working demo + report, or demo + report + paper draft?

Answer these and Phases 1–7 can be executed without further scope debate.

---

## 10. Critical path

```
Phase 0 (truth/unblock)
   └─> Phase 1 (data foundation) ──> Phase 2 (analytics engine)
                                        ├─> Phase 3 (prediction)  ──> Phase 4 (deviation)
                                        │        └──────────────┬──────────┘
                                        └───────────────────────┴─> Phase 5 (frontend)
                                                                     └─> Phase 6 (replay)
                                                                           └─> Phase 7 (validation)
```

The longest pole is **Phase 1**: every downstream claim depends on having real telemetry with known channel coverage. Start the FastF1 licence check and the ingestion spike in parallel with Phase 0, not after it.
