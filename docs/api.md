# docs/api.md

# API Reference

## Status
The API is implemented under `/api/v1` (see `backend/app/api/routes/`). The OpenAPI schema served at `/openapi.json` is the authoritative contract; the endpoint list further down is the original roadmap sketch and is kept only as historical context.

FastAPI auto-generates live interactive docs at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

Those become the source of truth for request/response schemas — plan to trim this file down to a short pointer to them, rather than hand-maintaining a duplicate list.

## Update semantics (PUT)

All `PUT` endpoints currently implement **partial updates**, not full replacement: send only the fields you want to change.

| Request | Result |
|---|---|
| Field omitted | Existing value is preserved |
| Field supplied with a value | Value is updated (after validation) |
| Explicit `null` for a nullable field (lap `sector_*_time_seconds`) | Value is cleared to `NULL` |
| Explicit `null` for a non-nullable field | `422` — the field cannot be cleared |
| Empty string for a text field | `422` — blank values are rejected |
| Empty body `{}` | `422` — at least one field must be provided |
| Unknown field | `422` — unsupported fields are rejected |
| Unknown resource id | `404` |
| Session type already used by the same race | `409` (session update only) |

Successful updates return `200` with the updated resource. Because the verb is `PUT` but the semantics are partial, clients must not assume that omitted fields are reset; a later revision may add `PATCH` and make `PUT` a full replacement.

## Original endpoint sketch (historical)
This table predates the implementation and is **not** the current contract — it is kept for context only. Use `/openapi.json` for the real paths and schemas.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/drivers` | List drivers |
| GET | `/api/races` | List races |
| GET | `/api/races/{race_id}` | Race detail |
| GET | `/api/telemetry/{session_id}` | Telemetry for a session |
| POST | `/api/telemetry/upload` | Upload telemetry data |
| GET | `/api/analysis/{session_id}` | Computed analysis for a session |

Endpoint names aren't final — per the README's Phase 3 note: *"Do not finalize endpoint names until requirements are clear."*

## Conventions (once implemented)
- Request/response bodies validated via Pydantic schemas in `backend/app/schemas/`.
- Errors returned as standard FastAPI `HTTPException` JSON bodies.
- Auth (Phase 6) will add a bearer-token requirement to endpoints that need it — none do yet.