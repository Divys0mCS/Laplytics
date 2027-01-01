"""Read-only consistency checks for private Phase 10 aggregate model evidence."""
from math import isfinite

from app.ops.release_evidence import HEX64

BATCH_CHECKS = frozenset({"phase6_research_gate", "calibration_event_support",
    "calibration_beats_persistence", "calibration_beats_recent_mean", "holdout_event_support",
    "holdout_beats_persistence", "holdout_beats_recent_mean", "holdout_interval_event_support"})
SHADOW_CHECKS = frozenset({"all_forecasts_accounted_for", "enough_scored_receipts",
    "retains_batch_supported_coverage", "beats_both_receipt_order_baselines", "receipt_order_interval_coverage"})


def all_true(checks, expected):
    return isinstance(checks, dict) and set(checks) == expected and all(v is True for v in checks.values())


def finite(value, low=0, high=None):
    return (type(value) in (int, float) and isfinite(value) and value >= low
            and (high is None or value <= high))


def count(value, minimum):
    return type(value) is int and value >= minimum


def model_checks(report):
    """A true result means an aggregate is reviewable, not genuine or approved."""
    checks = dict.fromkeys(("authorized_classification", "dataset_binding", "training_audit",
                            "batch_evaluation", "receipt_order_evaluation", "no_production_activation"), False)
    try:
        audit, phase6, batch, shadow = (report[k] for k in ("input_audit", "phase6_report", "batch", "shadow"))
        checks["authorized_classification"] = (
            report["classification"] == audit["classification"] == phase6["classification"]
            == batch["classification"] == "authorized_historical"
            and report["assessment"] == "reviewable_private_candidate")
        checks["dataset_binding"] = all(isinstance(v, str) and HEX64.fullmatch(v) is not None
            for v in (report.get("dataset_sha256"), phase6.get("corpus_fingerprint")))
        checks["training_audit"] = (audit["local_training_prerequisites_passed"] is True
            and audit["blockers"] == [] and count(audit["event_count"], 25)
            and audit["chronology_diagnostics"]["future_session_ends"] == 0
            and audit["chronology_diagnostics"]["future_availability_times"] == 0)
        batch_ok = (report["review_gate_passed"] is True and phase6["research_gate_passed"] is True
            and batch["extended_batch_gate_passed"] is True and all_true(batch["checks"], BATCH_CHECKS))
        for name in ("calibration", "holdout"):
            partition = batch["partitions"][name]
            expected = partition["expected_events"]
            batch_ok = batch_ok and count(expected, 5) and partition["scored_events"] == expected \
                and partition["adequate_events"] == expected and count(partition["scored_examples"], 100)
            for model in ("persistence", "recent_mean"):
                micro, macro = partition["paired_lap_metrics"], partition["equal_event_weight_mae_ms"]
                batch_ok = batch_ok and all(finite(v) for v in
                    (micro["candidate"]["mae_ms"], micro[model]["mae_ms"], macro["candidate"], macro[model])) \
                    and micro["candidate"]["mae_ms"] < micro[model]["mae_ms"] and macro["candidate"] < macro[model]
            if name == "holdout":
                coverage = partition["event_interval_coverage"]
                batch_ok = batch_ok and finite(coverage["mean"], .8, 1) and finite(coverage["min"], .7, 1) \
                    and coverage["events_at_least_70pct"] == expected
        checks["batch_evaluation"] = bool(batch_ok)
        checks["receipt_order_evaluation"] = (
            all_true(report["shadow_checks"], SHADOW_CHECKS) and shadow["forecast_accounting_passed"] is True
            and count(shadow["scored"], 100) and finite(shadow["scored_fraction_of_batch_supported"], .8, 1)
            and finite(shadow["interval_coverage"], .8, 1)
            and all(finite(shadow[k]) for k in ("model_mae_ms", "baseline_mae_ms", "recent_mean_mae_ms"))
            and shadow["model_mae_ms"] < min(shadow["baseline_mae_ms"], shadow["recent_mean_mae_ms"]))
        checks["no_production_activation"] = (report["real_model_approved"] is False
            and report["production_predictions_enabled"] is False and batch["production_approved"] is False
            and report["readiness"]["production_ready"] is False)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        # Missing/invalid fields fail closed; never disclose report contents.
        pass
    return checks
