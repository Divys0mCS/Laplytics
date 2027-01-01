"""Private fixed-candidate review with paired, event-weighted comparators.

These checks supplement the Phase 6 lap-weighted gate, never retrain the
candidate on the holdout, and never activate production.
"""
from collections import defaultdict
from math import ceil, sqrt
from random import Random
from statistics import mean

from app.prediction.historical.features import examples, split_events
from app.prediction.historical.model import Result, predictions
from app.prediction.historical.provenance import require_same_corpus

MIN_SCORED_EVENTS = 5
MIN_EVENT_EXAMPLES = 10
MIN_EVENT_DOMAIN = .8
MIN_EVENT_INTERVAL = .7
BOOTSTRAP_REPLICATES = 1000
MODELS = ("persistence", "recent_mean", "candidate")


def percentile(ordered, fraction):
    return ordered[ceil(len(ordered) * fraction) - 1] if ordered else None


def errors_summary(errors):
    if not errors:
        return None
    absolute = sorted(abs(e) for e in errors)
    return {"mae_ms": mean(absolute), "rmse_ms": sqrt(mean(e * e for e in errors)),
            "signed_bias_ms": mean(errors), "p90_absolute_error_ms": percentile(absolute, .9)}


def event_bootstrap(deltas):
    """Exploratory paired event-resampling interval, not a precision guarantee."""
    if len(deltas) < MIN_SCORED_EVENTS:
        return None
    rng = Random(41)
    estimates = sorted(mean(rng.choices(deltas, k=len(deltas))) for _ in range(BOOTSTRAP_REPLICATES))
    return {"event_count": len(deltas), "replicates": BOOTSTRAP_REPLICATES,
            "lower_ms": percentile(estimates, .025), "upper_ms": percentile(estimates, .975),
            "interpretation": "candidate minus baseline event MAE; exploratory event resampling"}


def partition_review(data, meetings, result):
    groups = defaultdict(list)
    for row in examples(data, meetings).rows:
        groups[row.meeting].append(row)
    all_errors = {name: [] for name in MODELS}
    events = []
    adequate, interval_events = 0, 0
    for meeting in sorted(meetings):
        rows = groups.get(meeting, [])
        pairs = predictions(result.candidate, rows)
        errors = {name: [] for name in MODELS}
        for row, estimate in pairs:
            errors["persistence"].append(row.features[0] - row.target_ms)
            errors["recent_mean"].append(row.features[1] - row.target_ms)
            errors["candidate"].append(estimate - row.target_ms)
        for name in MODELS:
            all_errors[name].extend(errors[name])
        if len(pairs) >= MIN_EVENT_EXAMPLES and len(pairs) / max(1, len(rows)) >= MIN_EVENT_DOMAIN:
            adequate += 1
        if not pairs:
            continue
        coverage = (sum(abs(error) <= result.radius_ms for error in errors["candidate"]) / len(pairs)
                    if result.radius_ms is not None else None)
        if coverage is not None and coverage >= MIN_EVENT_INTERVAL:
            interval_events += 1
        events.append({"mae": {name: mean(abs(error) for error in errors[name]) for name in MODELS},
                       "coverage": coverage})
    micro = {name: errors_summary(all_errors[name]) for name in MODELS}
    macro = {name: mean(event["mae"][name] for event in events) if events else None for name in MODELS}
    comparisons = {}
    for name in ("persistence", "recent_mean"):
        deltas = [event["mae"]["candidate"] - event["mae"][name] for event in events]
        comparisons[name] = {"event_mean_delta_ms": mean(deltas) if deltas else None,
                             "events_candidate_better": sum(delta < 0 for delta in deltas),
                             "event_bootstrap_95pct": event_bootstrap(deltas)}
    intervals = [event["coverage"] for event in events if event["coverage"] is not None]
    return {"expected_events": len(meetings), "scored_events": len(events),
            "adequate_events": adequate, "causal_examples": sum(map(len, groups.values())),
            "scored_examples": len(all_errors["candidate"]), "paired_lap_metrics": micro,
            "equal_event_weight_mae_ms": macro, "paired_event_comparisons": comparisons,
            "event_interval_coverage": {"mean": mean(intervals) if intervals else None,
                                        "min": min(intervals, default=None),
                                        "events_at_least_70pct": interval_events}}


def review_candidate(data, result: Result):
    require_same_corpus(data, result.classification, result.corpus_fingerprint)
    split = split_events(data)
    parts = {"calibration": partition_review(data, split.calibration, result),
             "holdout": partition_review(data, split.holdout, result)}
    checks = {"phase6_research_gate": result.gate_passed}
    for label, part in parts.items():
        checks[label + "_event_support"] = (part["adequate_events"] == part["expected_events"]
                                             and part["scored_events"] >= MIN_SCORED_EVENTS)
        micro, macro = part["paired_lap_metrics"], part["equal_event_weight_mae_ms"]
        for baseline in ("persistence", "recent_mean"):
            checks[label + "_beats_" + baseline] = bool(micro["candidate"] and micro[baseline]
                and micro["candidate"]["mae_ms"] < micro[baseline]["mae_ms"]
                and macro["candidate"] < macro[baseline])
    holdout = parts["holdout"]
    coverage = holdout["event_interval_coverage"]
    checks["holdout_interval_event_support"] = (coverage["mean"] is not None and coverage["mean"] >= .8
        and coverage["events_at_least_70pct"] == holdout["expected_events"])
    return {"classification": data.classification, "model": "historical-residual-ridge-v1",
            "checks": checks, "extended_batch_gate_passed": all(checks.values()),
            "partitions": parts, "production_approved": False,
            "limitations": [
                "All comparators scored on identical supported clean targets; no target values used in features.",
                "Equal event weighting avoids domination by events with many laps; missing events remain explicit.",
                "Event bootstrap is exploratory, correlated events and sparse samples limit inference.",
                "The preselected candidate is not tuned or selected based on held-out results.",
            ]}


def review_shadow(summary: dict):
    """Conservative receipt-order comparison, distinct from batch support."""
    model = summary["model_mae_ms"]
    return {
        "all_forecasts_accounted_for": summary["forecast_accounting_passed"],
        "enough_scored_receipts": summary["scored"] >= 100,
        "retains_batch_supported_coverage": (summary["scored_fraction_of_batch_supported"] is not None
            and .8 <= summary["scored_fraction_of_batch_supported"] <= 1),
        "beats_both_receipt_order_baselines": (model is not None
            and summary["baseline_mae_ms"] is not None and summary["recent_mean_mae_ms"] is not None
            and model < summary["baseline_mae_ms"] and model < summary["recent_mean_mae_ms"]),
        "receipt_order_interval_coverage": (summary["interval_coverage"] is not None
            and summary["interval_coverage"] >= .8),
    }
