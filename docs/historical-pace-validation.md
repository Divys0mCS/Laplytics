# Phase 6 — Private historical model validation and release readiness

## What is and is not complete

The repository now contains a separate offline historical next-lap research
pipeline. Phase 5's synthetic model remains separate and unchanged. Historical
application routes, live fixture routes, database schema and production flags
are unchanged. No historical training file satisfying the contract and data-use
permission was supplied or verified in this development session. The small
bundled example CSV is insufficient for a credible event-level evaluation.
Tests use original fictional records only. No real-race accuracy is claimed.

## Authorized input

Obtain explicit authorization for data access, private model training and
retention before constructing an export. Permission to use the historical
website or read a provider endpoint is not automatically model-training or
public redistribution permission. Record the approval privately. The CLI
requires operator attestation; it cannot verify a license. Do not include
data, credentials, or permission documents in Git. Use a local ignored
directory outside the checkout (preferred), or `backend/data/private/`, which is excluded from Git and the backend Docker build context. Store reports and any local artifacts outside the checkout or under `private-research/`. Never copy them into a deployment image.

Input is UTF-8 JSON. Complete example of the format below (fictional values,
intentionally insufficient for training and marked as test data):

```json
{
  "version": "historical-pace-v1",
  "classification": "test_fixture",
  "source": "fixture:example",
  "authorization_reference": "original example",
  "sessions": [{
    "meeting_key": 1,
    "session_key": 10,
    "kind": "race",
    "starts_at": "2024-01-01T12:00:00Z",
    "ends_at": "2024-01-01T14:00:00Z",
    "drivers": [11]
  }],
  "laps": [{
    "session_key": 10,
    "driver_number": 11,
    "lap_number": 1,
    "completed_at": "2024-01-01T12:01:30Z",
    "available_at": "2024-01-01T12:01:31Z",
    "duration_ms": 90000,
    "quality": "clean"
  }]
}
```

For genuinely authorized data only, use classification
`authorized_historical`, a non-fixture source label and the operator's
actual authorization reference. Each file describes a single source namespace.
Provider IDs must not be guessed from local database IDs. Meeting keys group
all sessions of the same event. Session kind is one of practice, qualifying,
race, sprint, sprint_qualifying. Times must be timezone-aware. `available_at`
is when the complete timing+quality report became available, **not** the time
of the later download and not a fabricated zero delay. If it is unknown,
obtain timestamped evidence or exclude the report; do not invent fields.
Quality is clean, pit, neutralized, invalid or unknown. Unknown evidence is
not clean. Lap durations are integer milliseconds, bounded to 10–600 seconds
as an implementation sanity range, not a rule about valid race laps.

The validator rejects unknown fields, duplicate identities, inconsistent
source classifications and session/driver scope, invalid report chronology,
and files above 64 MiB/200,000 lap records. Missing lap numbers are allowed
but break contiguous history.

## Run privately

From the backend directory, with dependencies installed:

```powershell
python -m scripts.evaluate_historical_pace
python -m scripts.evaluate_historical_pace --data data/private/authorized-laps.json --confirm-private-authorization
```

First command reports pending readiness gates and exits 2. Second command
requires actual operator authorization and reports aggregate JSON to stdout.
Exit 0 means the *offline research gate* passed, 2 means missing/invalid input
or unsupported chronology, 3 means the research gate did not pass. It never
writes an artifact, changes a database, starts a provider, or enables serving.
Keep output private; it includes a source-file hash for reproducibility. Raw
validation exceptions, IDs, timing records and private authorization evidence
are not printed.

## Evaluation and leakage prevention

At least 12 distinct events required; split 60/20/20 by whole event, strictly
chronological including delayed report availability. Train fixed residual Ridge
(alpha=1) based on last observed lap plus recent clean-lap history (maximum
three contiguous laps). Features cannot access the target duration, target
quality or later reports. Actual target quality is used solely to define
conditional retrospective evaluation; not during inference. Session kinds and
numeric domains must have training support. No extrapolation; abstain and
report coverage. Calibrate finite-sample-adjusted 90% nominal interval from
calibration residuals; report held-out MAE/RMSE relative to persistence on the
same supported subset, attrition, session-kind and event error dispersion.
Require >=100 eligible examples per calibration and holdout, >=80% domain
coverage among otherwise eligible examples, beat persistence MAE on both, and
>=80% held-out interval coverage. The fixed threshold is an engineering gate,
not statistically guaranteed real-race coverage; correlated laps are not
independent. Do not tune against this holdout or infer missing qualities.
The private observed-pace diagnostic reports median and MAD of clean laps by
session-driver; CLI prints only counts and anonymized aggregate error summaries.

Replay held-out reports by their actual availability rather than completion
order. Forecast from newest checkpoint only, discard stale reports, allow
at most three report objects per driver, never score a target completed before
the forecast, and record bounded inference latency and abstention counts. The
fixture tests verify the replay and batch model evaluation agree for an
ordered fictional dataset. Real-data replay may differ when packets arrive
late or out of order; report restrictions rather than hiding them.

## Production gates (not passed by this milestone)

- Provide authorized real historical data and a new held-out evaluation.
- Confirm provider terms for the desired live data transport, storage and
  public display; validate supported real timing semantics independently.
- Implement private staging transport and source-aware live inference, with
  drift, missingness, latency, fail-closed behavior, workload measurement,
  rollback and operator approval. No direct connection to an unverified feed.
- Review model-performance, coverage, rights, privacy and staged evidence; only
  then consider an explicitly approved production release.

Use the existing Phase 5 synthetic dashboard for UI demonstration. Running
the private historical CLI does not activate anything in the deployed app.
