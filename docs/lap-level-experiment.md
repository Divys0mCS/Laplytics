# P16.7 — Separate retrospective lap-level pace experiment

This is a deliberately **different research task** from the original
Phase 16 next-observed-speed experiment. Lap-level CSV and weather CSV data
do not establish independent car/location observations. They cannot pass
the original full-session telemetry gates.

## Input and permission

Use already authorized local exports for one declared season and event,
with both lap and weather CSVs for Practice 1, Practice 2, Practice 3,
Qualifying and Race. The expected filenames follow the pattern:

```text
<year>-<event>-Practice 1.csv
<year>-<event>-Practice 1-weather.csv
...
<year>-<event>-Race.csv
<year>-<event>-Race-weather.csv
```

Keep them outside the repository or in an ignored private subdirectory.
Never commit external data, authorization references, row-level predictions,
private evaluation reports, or model weights. The CLI demands separate
operator declarations for authorized private data and model training/
evaluation. These declarations are not independent proof of underlying
rights. See [processed archive qualification](tracinginsights-qualification.md)
and the original research rights gate.

From `backend/` on PowerShell, using a fictional example path and event:

```powershell
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Private source authorization reference"
$env:LAPLYTICS_ML_APPROVAL_REFERENCE = Read-Host "Specific ML training/evaluation authorization reference"
python -m scripts.evaluate_lap_level_weekend --directory data/private/weekend --season 2024 --event "Fictional Grand Prix" --confirm-private-authorization --confirm-training-authorization
```

No network, database, or model artifact writes occur.

## Method and safeguards

The retrospective label is the next consecutive **completed, timed,
non-pit lap** for the same driver and session. Both laps must have recorded
valid timing, non-deleted, non-generated and accurate flags; missing laps,
pit entries/exits, invalid timing and missing prior tyre measurements are
not bridged. These flags may be assigned or corrected after the session:
this is an outcome-conditioned cohort, not a pre-lap eligibility classifier.
A valid timed lap is not necessarily a fast lap; warm-up, cool-down and
traffic laps can still exist. No optimal-pace or strategy claim is made.

At the anchor (the previous lap's recorded end), features use only the
previous lap's elapsed time, tyre life and compound, anchor elapsed session
time, and the latest independent weather CSV row at or before the anchor
(with a maximum age of 180 source seconds). Lap timing fields are checked
against each other. The target lap's timing is used as label only; its
tyre state, speed traps, sectors, lap-level weather joins, and other outcome
information never become feature inputs. A gap in eligible laps does not
cause the prediction target to jump to the next usable row.

Session metadata is taken from the declared filenames and the consistency
of the relative times and naive lap start dates. This is not independently
verified circuit identity, UTC, source availability or live provider receipt
time. All five sessions must have chronological nonoverlapping source-clock
ranges and distinct files. Each CSV is bounded to 8 MiB and 20,000 rows. Finite weather values must
fall within broad diagnostic envelopes (not certification of source accuracy);
out-of-envelope readings reject the input instead of being silently clipped.

The fixed experiment plan is:

| Session | Role |
|---|---|
| Practice 1 and Practice 2 | Fit scaler and Ridge (alpha = 1) |
| Practice 3 | Development diagnostic |
| Qualifying | Exploratory domain-shift diagnostic |
| Race | Exploratory domain-shift diagnostic |

The persistence baseline predicts the previous completed lap time. Report MAE
and RMSE in seconds separately for each assessment session, along with
the eligible-example counts and whether the candidate strictly improves MAE
on each assessment session and all of them. This diagnostic is not a release
gate. No model selection or tuning uses any assessment
session. No driver identifiers are model inputs. Even with session isolation,
the same drivers and circuit occur in multiple sessions; qualifying and race
are substantially different conditions from practice. Repeated analysis of
these data remains exploratory, and must not be described as untouched
cross-circuit testing.

Exit 0 means the exploratory computation completed, **not** that the
candidate improved or is ready for deployment. Exit 2 rejects an invalid
scope, insufficient samples, schema, authorization or chronology.
Production inference, strategy prediction and the original observed
telemetry experiment remain disabled.

## Next research milestone

Collect separately authorized lap/weather weekends from multiple distinct
circuits. Pre-register circuit-isolated training, development and untouched
test groups, identify the relevant domain (practice, qualifying or race)
and evaluate a like-for-like target, including naive persistence as baseline.
Keep failed candidate results; do not tune repeatedly against the current
event's exploratory race or qualifying results. This milestone establishes
an executable separate workflow and a genuine one-event exploratory study,
not model readiness or cross-circuit acceptance.
