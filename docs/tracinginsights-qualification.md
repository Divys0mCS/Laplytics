# P16.6 — Processed external archive qualification

## Decision

TracingInsights is a candidate historical analysis source, not a substitute
for the independent car/location observations required by the existing
Phase 16 full-session research experiment. A successful review of its
processed per-lap JSON must never produce a successful raw archive gate.

Sources: [data archives](https://tracinginsights.com/data/),
[2026 data reference](https://github.com/TracingInsights/2026/blob/main/DATA_REFERENCE.md),
[telemetry schema](https://github.com/TracingInsights/2026/blob/main/schemas/telemetry.schema.json)
and [extractor](https://github.com/TracingInsights/2026/blob/main/R.py).
Check the applicable [site terms](https://tracinginsights.com/terms) and
[Formula 1 rights guidelines](https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt)
before any data use. The repository software license, public access, and an
operator's confirmation are not independent proof of underlying rights.

The documented format merges telemetry for individual laps; its relative
time array can be accompanied by processed, aligned car/position data,
derived acceleration, and missing-value markers. The extractor's
`get_telemetry()` path does not preserve the original observation source and
absolute measurement timestamp columns in the documented output.
Reconstructing dates from a lap start plus this array would not restore
independent measurement timestamps. Even perfect within-lap coverage
does not establish continuous full-session coverage, especially between laps.

## Private read-only diagnostic

Use only an already authorized local session directory, for example:

```text
backend/data/private/ti-session/
  session_info.json
  drivers.json
  AAA/
    laptimes.json
    1_tel.json
    2_tel.json
```

`AAA` and the paths are fictional examples. Select one to four driver codes
that exist in the session. With a nonsecret reference to the applicable
private authorization, run from `backend/`:

```powershell
$env:LAPLYTICS_REPLAY_APPROVAL_REFERENCE = Read-Host "Private source-review authorization reference"
python -m scripts.review_tracinginsights --session data/private/ti-session --driver AAA --confirm-private-authorization
```

The CLI does not fetch data, scrape the website, train a model, normalize
processed samples to OpenF1 packets, save a file, or alter the public app.
Keep any local report private. An aggregate JSON report records:

- Provider metadata identifiers and reported terminal status (not a verified
  OpenF1 identity crosswalk or completed-session certificate).
- Timing-listed laps, usable anchors, missing telemetry files and processed
  sample counts for the selected drivers.
- Within-lap sample gaps/typical intervals, complete car values, missing
  fields and values outside diagnostic envelopes. The reported typical
  interval is the median of each inspected lap's median interval, not
  a raw session sampling-rate estimate.
- Presence of source/timestamp columns, an exact-content fingerprint, and
  explicit negative raw-provenance, coverage and ML-enablement flags.

The diagnostic reads one file at a time, up to 4 MiB per file, 64 MiB total,
512 files and 500,000 processed samples; a selected driver may list up to
150 laps, with at most 20,000 samples per lap. Unlisted laps and unselected
drivers are not coverage evidence. Files with mismatched identities, invalid
column dimensions, nonfinite time values or non-increasing relative times
are rejected; missing measurements are never synthesized or clipped.
Field presence does not verify observation provenance.

Exit 3 means the diagnostic ran but the processed format is ineligible for
the observed-source experiment (including when every listed lap is present).
Exit 2 means an authorization, schema, path or resource-limit error. Neither
exit permits ML or production activation. Tests use original fictional JSON.

## Remaining real-data acceptance

Obtain separately authorized, independently timed raw car and location
exports spanning the declared sessions and selected drivers, retaining
source flags/timestamps and source session/meeting/circuit identities.
Verify their identity crosswalk and chronological coverage independently;
do not present this processed JSON or a merged/resampled CSV as that raw
source. Materialize the existing private archive format only when the source
contract is met. Use the Phase 16 experiment's existing 6–12 session,
two-circuit-per-role and previously-reviewed-circuit exclusion gates.
The untouched test partition must not be used to tune the candidate.

No external data, private approval reference, archive report, or model
artifact belongs in version control. Full raw-session integration, successful
real experiment evaluation, original provider receipts and production
activation remain unverified.
