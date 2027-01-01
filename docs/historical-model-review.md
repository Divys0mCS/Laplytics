# Phase 10 — Private historical model review

Phase 10 strengthens the existing Phase 6 fixed residual Ridge workflow; it
does not claim genuine F1 accuracy. No permitted, contract-compliant actual
training file was provided, so the development and CI acceptance run only
on original fictional data. Live-provider validation remains a separate Phase
9 gate. Public historical routes, the original demo predictor, and real
production inference remain unchanged.

## Run the offline self-test

After updating and rebuilding the local Compose app:

```powershell
docker compose -p racepulse-historical exec backend python -m scripts.review_historical_pace --self-test
```

Or from the backend host Python environment:

```powershell
python -m scripts.review_historical_pace --self-test
```

The original deterministic generator creates 30 fictional events (60 sessions,
four fictitious drivers per session, 3,840 lap reports), including pit,
unknown and neutralized report quality and deliberately late availability.
The event split is 18 train / 6 calibration / 6 holdout. It is a test of the
evaluation algorithm, not training on actual F1 data. No private file, provider,
or database is accessed. Output must say `classification: test_fixture` and
`assessment: synthetic_only`; even if the mathematical checks pass,
`real_model_approved` and `production_predictions_enabled` remain false.
CI publishes only the synthetic aggregate `historical-review-self-test` artifact.
A self-test pass validates the software path, not a real model or its quality.

## Run with an authorized historical corpus

Obtain explicit data access, private model-training and retention permission
for the particular completed-session reports. A public historical API or
local lap duration does not establish availability timestamps, clean-lap
quality or training rights. See [Phase 6's schema](historical-pace-validation.md).
No source file should be guessed, downloaded without permission, or relabelled
from a fixture. Require actual completion timestamps and observed report
availability times, and use unknown quality when not verified. Do not derive
these from approximate starts, downloaded time or synthetic delays. The
existing historical browsing dataset by itself does not meet this contract.

Keep the file in an ignored `backend/data/private/` location or outside Git,
preferably outside the checkout. Set `classification: authorized_historical`,
actual source namespace and actual local authorization reference only where
true. The validator cannot establish the truth of that attestation. No raw
corpus, credentials, approval document, private report or learned coefficients
should be committed or published. The Docker build excludes these private
directories; run real-data review in your host Python environment.

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_historical_pace --data data/private/authorized-laps.json --confirm-private-authorization --audit-only
```

This emits aggregate readiness (event split, report quality, chronology,
availability delay, broken history, causal sample size). It does not fit a
model. It will block insufficient or overlapping event windows, insufficient
eligible samples, and future sessions/report availability. Diagnostic
duration/completion discrepancies are reported explicitly, not repaired or
silently treated as evidence of bad quality.

When the dataset is suitable, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.review_historical_pace --data data/private/authorized-laps.json --confirm-private-authorization
```

This prints an aggregate-only report to local stdout. It does not persist an
estimator or write a database; only the operator may retain permitted outputs.
Exit 0 means a candidate is reviewable privately, 2 means configuration/rights
declaration/schema prerequisites rejected, and 3 means one or more review
criteria failed. None authorizes inference or certifies provenance.

The original Phase 6 command remains available for its original offline gate
with the added input audit. Use the new review command for the stronger
Phase 10 criteria. Do not tune against the held-out events; collect new
independent events for subsequent model selection.

## Evaluation design

- The fixed residual Ridge (alpha=1) uses only the last clean observed lap
  and up to three consecutive clean available reports. It abstains outside
  supported training domains. No target quality, duration or future report is
  used in the features. Scoring is conditional on a subsequently clean target,
  not an unconditional race-lap prediction.
- The canonical corpus fingerprint binds the fit and all subsequent evaluation
  to exact normalized timestamps, values, scope and declared provenance.
  Reordering and representing the same instants at different UTC offsets does
  not alter this fingerprint. Changing any included data requires a fresh
  evaluation; the fingerprint is not a signature or a rights check. The
  original byte hash is also recorded for a private real-data run.
- The unchanged chronological whole-event 60/20/20 split prevents same-event
  train/holdout leakage. Calibration and holdout each need at least 100
  supported examples and sufficient domain coverage under Phase 6. Phase 10
  additionally requires at least five scored events each, at least ten
  supported examples and >=80% domain coverage in every expected event. These
  conservative thresholds call for at least 25 events plus adequate coverage.
- Compare last-lap persistence and the mean of the same contiguous available
  history with Ridge on the identical supported targets. Report lap-weighted
  MAE, RMSE, signed bias and p90 absolute error plus equal-event-weighted MAE
  and paired event wins/differences. Candidate must beat both baselines in
  lap-weighted and event-weighted MAE in calibration and holdout.
- A reproducible 1,000-replicate paired event-bootstrap interval is exploratory
  rather than a statistical guarantee, especially with few events or correlated
  seasons. No interval is reported with fewer than five scored events; it is
  not used to tune or select the candidate.
- The original nominal 90% calibration residual interval is conditional on
  supported clean targets. Additional holdout checks require equal-event
  mean coverage >=80% and at least 70% coverage in each expected event.
- Receipt-time shadow replay must account for every emitted forecast as
  scored, excluded after receipt, superseded by a newer checkpoint or pending
  at end; it never scores a lap that completed before the forecast. Require
  at least 100 scored receipts, 80–100% of the batch-supported sample, candidate
  MAE below both receipt-order baselines and >=80% interval coverage.
- Runtime Python, NumPy and scikit-learn versions are recorded; floating
  results may differ by platform. No external model, pickle file, hosted
  prediction service or serialized weights are loaded.

## Remaining gates

The current dataset is fictional. A genuine authorized historical corpus
must pass this offline review and independent provenance/quality checks before
any claim of real F1 accuracy. No direct inference from the current live feed
is allowed because Laplytics has not verified actual lap-completion times,
quality classification and receipt chronology for real sessions. Keep model
serving disabled until independent race-session staging, permission for
intended use/audience, drift/operational review and explicit deployment
approval are satisfied. Do not publish or automatically deploy the model on
the strength of a synthetic test or a short operator sample.
