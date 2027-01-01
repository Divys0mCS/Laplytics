"""Aggregate readiness audit before fitting; never guesses missing timing evidence."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import ceil

from app.prediction.historical.dataset import Dataset
from app.prediction.historical.features import examples, split_events
from app.prediction.historical.model import MIN_EVAL

QUALITIES = ("clean", "pit", "neutralized", "invalid", "unknown")


def quantile(values, fraction):
    return round(values[ceil(len(values) * fraction) - 1], 3) if values else None


def audit_dataset(data: Dataset, *, now=None) -> dict:
    """Summaries only: no names, event/session/driver identities or raw timestamps.

    A passed audit establishes local schema/volume/chronology readiness, not
    provenance truth, clean-lap correctness, or any model accuracy.
    """
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Audit clock must include timezone")
    qualities = Counter(lap.quality for lap in data.laps)
    declared = {(s.session_key, driver) for s in data.sessions for driver in s.drivers}
    streams = defaultdict(list)
    for lap in data.laps:
        streams[(lap.session_key, lap.driver_number)].append(lap)
    gaps = inverted = mismatches = 0
    for reports in streams.values():
        ordered = sorted(reports, key=lambda r: r.lap_number)
        for before, after in zip(ordered, ordered[1:]):
            if after.available_at <= before.available_at:
                inverted += 1
            if after.lap_number != before.lap_number + 1:
                gaps += 1
                continue
            # Diagnostic only: source duration should ordinarily agree with the
            # elapsed interval between consecutive reported actual completions.
            # Do not repair timestamps, classify quality, or exclude silently.
            elapsed_ms = (after.completed_at - before.completed_at).total_seconds() * 1000
            if abs(elapsed_ms - after.duration_ms) > 1000:
                mismatches += 1
    delays = sorted((lap.available_at - lap.completed_at).total_seconds() * 1000 for lap in data.laps)
    future_sessions = sum(s.ends_at > now for s in data.sessions)
    future_reports = sum(r.available_at > now for r in data.laps)
    blockers = []
    groups = None
    try:
        partition = split_events(data)
    except ValueError:
        blockers.append("insufficient_or_overlapping_event_windows")
    else:
        groups = {}
        for label, meetings in (("train", partition.train), ("calibration", partition.calibration),
                                ("holdout", partition.holdout)):
            group = examples(data, meetings)
            groups[label] = {"events": len(meetings), "considered": group.considered,
                "eligible_examples": len(group.rows), "excluded_quality": group.excluded_quality,
                "excluded_history": group.excluded_history, "excluded_late": group.excluded_late,
                "events_with_examples": len({r.meeting for r in group.rows})}
            if len(group.rows) < MIN_EVAL:
                blockers.append(label + "_insufficient_eligible_examples")
    if future_sessions or future_reports:
        blockers.append("historical_window_not_completed")
    return {
        "classification": data.classification,
        "local_training_prerequisites_passed": not blockers,
        "actual_data_rights_verified": False,
        "real_data_validation_completed": False,
        "production_approved": False,
        "blockers": blockers,
        "event_count": len({s.meeting_key for s in data.sessions}),
        "session_count": len(data.sessions),
        "lap_report_count": len(data.laps),
        "quality_counts": {quality: qualities[quality] for quality in QUALITIES},
        "driver_session_groups": {"declared": len(declared), "with_reports": len(streams),
                                  "without_reports": len(declared - streams.keys())},
        "chronology_diagnostics": {
            "noncontiguous_lap_transitions": gaps, "nonincreasing_availability_transitions": inverted,
            "adjacent_duration_disagreements_over_1000ms": mismatches,
            "future_session_ends": future_sessions, "future_availability_times": future_reports,
            "report_delay_ms": {"p50": quantile(delays, .5), "p95": quantile(delays, .95),
                                "max": quantile(delays, 1)},
        },
        "partitions": groups,
        "limitations": ["Declared provenance and quality are not verified by the audit.",
                        "Counts describe available reports, not missing provider records.",
                        "Timing disagreements are diagnostic; source values are not repaired."],
    }
