# Archived ML implementation — do not merge

This draft restores the complete experimental implementation from the
pre-cleanup Phase 16.7 source tree (commit
`64d0ec09f75b7fb7808ca1f4327246d6522d952b`). The active project remains
telemetry-first; no new model has been trained or verified here.

## Contents

- Expected-speed and historical pace research, feature engineering,
  evaluation, readiness gates, offline replay experiments and synthetic artifacts.
- Synthetic live forecast API/UI and private-stage model gate.
- Original ML scripts, unit/frontend/browser checks, requirements and CI.
- Original ML technical documentation and source qualification.

The current root telemetry roadmap and historical session coverage guide are
retained. This is a source snapshot, not a trained model release or a
commitment to preserve the original experimental design. Data files,
credentials and private evidence are not added by this archive.

## Restart criteria

1. Obtain permitted training and evaluation inputs, preserving provenance,
   sample semantics and source precision. Do not invent missing observations.
2. Decide a specific target and evaluation protocol appropriate to the data
   actually available. Make training/development/test partitions independent.
3. Rebase/reconcile this archive with the evolved telemetry contracts and UI.
4. Re-run baseline comparisons, held-out evaluation, leakage checks, failure
   handling and all telemetry regressions. Keep predictions disabled until
   review approves their intended use.
5. Review actual evidence, dependencies, privacy, and rights separately.
   Only then make a new merge decision; do not merge this draft unchanged.

This PR is based on the telemetry-cleanup branch until that cleanup merges.
Retarget it to main after the cleanup merges; do not merge the archive into
the telemetry-cleanup branch.
