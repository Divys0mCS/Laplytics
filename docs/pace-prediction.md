# Phase 5 — Experimental next-lap pace prediction

## Scope and safety
The research demo trains solely on 40 deterministic original simulated sessions
(4 drivers, 8 completed laps each; 1,280 lap records). It does not connect to a
provider, load real timing data, train on production data, or change the
historical database. This model is **not validated for actual F1 races**.

Prediction estimates the next completed lap's duration in milliseconds, using the
last one to three already-completed laps for the same driver and session. No
current-target lap sectors, current-target telemetry, target duration, other driver
results or subsequent laps are used as features. Missing or inconsistent history,
unknown session/source, stale epoch or lap, out-of-range features and terminal
streams return unavailable instead of guessing.

## Reproduce offline
From `backend/`, using the existing pinned/minimum requirements:

```sh
python -m scripts.train_synthetic_pace > /tmp/synthetic-pace-1.json
python -m pytest tests/unit -q
```

The checked-in JSON artifact is a reviewed fixed candidate; the command does not
overwrite it. Review any changes before updating it. Floating-point values can
vary marginally across numerical library versions. No pickle/code-bearing model
format or arbitrary artifact upload is supported.

The split comprises 24 training, 8 calibration and 8 test sessions in strictly
chronological order. Train contains 672 supervised examples, calibration 224,
holdout 224. A one-step persistence comparator predicts the last lap duration.
The candidate is a fixed Ridge regression on last time, mean of last three,
last-minus-mean and recent history count. The candidate and calibration rule are
fixed before final holdout evaluation. The same held-out sessions must not be
reused to tune or repeatedly select future models.

| Synthetic evaluation | Persistence MAE | Ridge MAE | Persistence RMSE | Ridge RMSE |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 430.92 ms | 361.31 ms | 525.66 ms | 456.68 ms |
| Holdout | 451.26 ms | 399.74 ms | 564.90 ms | 492.71 ms |

Holdout MAE improvement: approximately 11.4%. The 90% nominal calibration
interval uses the finite-sample adjusted absolute-residual quantile
(approximately ±771 ms); observed holdout coverage is 199/224 (88.84%).
Correlated samples within drivers/sessions mean no independent-sample coverage
guarantee. These are simulation-only metrics, not real-race performance.
The fixture gate requires minimum 100 examples in each evaluation partition,
lower MAE than persistence on both partitions, and at least 80% observed
holdout coverage. A failed gate disallows the artifact; it is not an excuse to
tune on holdout.

## Local dashboard and API

Use the existing live fixture setup in [live-dashboard.md](live-dashboard.md).
The next-lap panel is separate from measured timings; it displays an estimate,
baseline and synthetic calibrated interval. It updates only at selected-driver
or completed-lap changes, cancels stale requests, and clears on disconnect,
terminal replay or unavailable inference. It is unavailable in production.

`GET /api/v1/live/sessions/42/prediction?driver=22&completed_laps=1&epoch=<current-uuid>`
only reads the running synthetic runtime's already-received timing records.
The existing WebSocket supplies the checkpoint; an API call never starts a
producer. Successful responses contain scope, epoch, driver, completed count,
target lap, provenance, source observation time, estimate, baseline and interval.
Unavailable responses contain reason and scope. Responses are non-cacheable.
The endpoint shares the existing development/test and fixture feature gate.

## Release checks
- Strict dataset validation and whole-session chronological partition.
- Causal feature and target separation, independent driver histories.
- Reproducible fit, persistence comparison, calibration/holdout metrics.
- JSON-only artifact validation, finite values, ranges, failure gate.
- No provider, DB or implicit producer side effects.
- API scope/lifecycle checks, production disabled, no stale UI estimates.
- Unit, PostgreSQL integration, frontend and desktop/mobile Chromium CI.

## Before real-race release
Obtain authorized telemetry and appropriate data rights; verify availability,
source and timestamp semantics and missingness. Build a separately versioned
offline real dataset with event/session-level chronology and a genuinely new
holdout. Track race conditions, pit/invalid laps, calibration by session type,
distribution shift and latency. Re-evaluate baseline and intervals, obtain
explicit approval and implement operational model monitoring/rollback.
Do not enable this synthetic artifact against real data.
