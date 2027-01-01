# Phase 15 — Multi-session historical research readiness

This phase adds (1) multi-circuit archive coverage review, (2) bounded ordered
chunk processing across a declared complete session window, (3) causal
source-time feature engineering, (4) one-second next-observed-speed labels and
circuit-isolated splits, and (5) offline evaluation of a fixed Ridge candidate
against a last-observed-speed baseline. No model is served, persisted, or
enabled by these tools. The public historical service is unchanged.

## P15.1 — Review separately scoped archives

Use the [Phase 14 historical collector](historical-replay-review.md) or other
authorized local archives. Verify each circuit identifier against the actual
provider session metadata and record it privately. Supply three to eight
distinct completed **meetings**, not three excerpts from the same event.
Archive fingerprints bind the source manifest and actual ordered packet
contents; they are not proof of provenance or circuit identity. The tool
requires the same archive-level coverage gate from P14 for each sample and
at least three declared distinct circuits.

Example (paths and identifiers are illustrative, use locally verified ones):

```powershell
cd backend
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Approved private data-use reference"
.\.venv\Scripts\python.exe -m scripts.review_replay_corpus --sample 61 data/private/p14-singapore-sample --sample 2 data/private/p15-silverstone --sample 39 data/private/p15-third-circuit --confirm-private-authorization
```

These are selected-driver excerpts, not full race coverage. Do not repeatedly
retrieve large volumes, circumvent access or rate limits, or share raw archives.
An invalid provider record rejects the archive; no automatic repair or retry
silently promotes it into accepted data.

## P15.2 — Ordered session chunks

```powershell
.\.venv\Scripts\python.exe -m scripts.review_replay_session --chunk data/private/session-chunk-1 --chunk data/private/session-chunk-2 --confirm-private-authorization
```

Prepare the chunks from already authorized local material. Each is subject to
existing 30-minute/32 MiB/150,000-record limits. All chunks must have exactly
the same completed session and selected driver manifest, appear in increasing
source-time order and not overlap. The review accepts up to 24 chunks, six
declared session hours and 1.2 million total records, loading only one chunk
at a time. It runs the existing state consumer and takes source-time snapshots.
It checks leading, trailing and cross-chunk gaps per driver/channel, record
accounting, conflicts and stale observations. A full-window pass requires
car/location observations for every declared driver, all gaps ≤2 source
seconds, boundary gaps ≤5 seconds and ≥90% complete car samples; this is a
strict local engineering threshold, not proof of official coverage.

The clock is virtual: receipts are mapped onto original source offsets, with
no sleep or actual provider receipt reconstruction. Wall time is local
processing, not sustained wall-clock operation; the traced allocation peak
includes chunk loading, not full process RSS. It does not verify all race
entrants, network performance, or 24-hour host uptime. Small genuine
excerpts should return limited coverage, even if processing/accounting pass.

```powershell
.\.venv\Scripts\python.exe -m scripts.review_replay_session --self-test
```

The self-test generates a fictional one-hour session of two drivers and four
chunks (14,400 observations). It makes no external network requests and cannot
be counted as genuine full-session evidence.

## P15.3–P15.4 — Causal features, labels, and splitting

The experimental offline task predicts the next **observed car speed** at or
after one source second, with a tolerance of 0.5 seconds. It is not lap time,
race outcome, strategy, optimal driving advice or real-time prediction.
The trailing feature window is five source seconds, with ≥4 seconds of
coverage, ≥3 complete car samples, max internal gap 1.5 seconds and at most
one anchor per source-second bucket. Features use observed values only:
last/mean/range of speed, speed slope, mean throttle, brake-active sample
fraction, latest gear and mean RPM. Missing points do not become zeros,
values are not interpolated and no future samples enter a feature window.

Labels only come from the same driver/session/archive after the anchor, never
another archive or synthesized timing. The dataset is in memory, limited to
100,000 examples, and fingerprints include the declared circuit assignment.
The evaluator holds out each whole circuit in turn, rejects repeated meeting
or session group assignments, duplicated examples, and insufficient circuit
support (minimum 10 examples per circuit). Driver/session/circuit identifiers
are metadata for isolation, not input features. Standardization is fitted
within each training fold, no hyperparameter tuning on held-out data.
No saved preprocessing, model artifact or row-level predictions is produced.

## P15.5 — Rights gate and offline evaluation

Formula 1's [published rights guidelines](https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt)
restrict use of its rights for data mining and AI without express authorization.
OpenF1's historical access terms do not by themselves establish that a
particular user may train or evaluate models on the supplied materials.
Confirm the relevant rights holder has specifically permitted your intended
training **and** evaluation before using actual archive data. The following
is available to an operator with that documented permission, on approved
private local data only; neither the flags nor a reference constitute a grant
or independent legal verification. No permission is required for original
fictional self-test data.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_replay_research --self-test
```

For legitimately authorized training and evaluation only:

```powershell
$env:LAPLYTICS_ML_APPROVAL_REFERENCE = Read-Host "Nonsecret reference to specific training and evaluation rights"
.\.venv\Scripts\python.exe -m scripts.evaluate_replay_research --sample 61 data/private/p14-singapore-sample --sample 2 data/private/p15-silverstone --sample 39 data/private/p15-third-circuit --confirm-private-authorization --confirm-training-authorization
```

The CLI checks the model-use permission declaration before archive loading or
training. It uses fixed Ridge regression (alpha=1) with feature scaling fitted
only on training groups. Compare MAE and RMSE in km/h against a no-learning
persistence baseline (current observed speed). A candidate must improve
weighted held-out MAE by ≥5% and win a strict majority of circuit folds to
report an offline improvement; this engineering gate does not establish
statistical significance, transferable performance or operational suitability.
Exit 3 means the baseline was not beaten under the preregistered criterion;
exit 2 means blocked/rejected; fictional self-test exits 0 when its structural
checks succeed. A negative result is valid; do not tune repeatedly against
these held-out circuits. Obtain separately authorized training/development and
novel test events before another candidate evaluation.

Original source timestamps are not original receipt/availability times,
sample density is unequal and multiple neighboring feature windows overlap.
Even circuit-isolated offline tests cannot validate real-time prediction or
guarantee physical source accuracy. The real-live, ML inference and production
release flags remain disabled regardless of a candidate's evaluation result.
Do not commit the private corpus, authorization reference, evaluation outputs,
learned weights or individual predictions.
