"""Private observed pace and conditional model diagnostics, independent of standings."""
from collections import defaultdict
from statistics import median

from app.prediction.historical.dataset import Dataset
from app.prediction.historical.features import examples, split_events
from app.prediction.historical.model import Result, metric_summary, predictions
from app.prediction.historical.provenance import require_same_corpus


def driver_pace(data: Dataset) -> tuple[dict,...]:
    """One local summary per session-driver, no across-circuit rankings."""
    reports=defaultdict(list)
    for lap in data.laps:
        reports[(lap.session_key,lap.driver_number)].append(lap)
    rows=[]
    for (session,driver),laps in sorted(reports.items()):
        times=[lap.duration_ms for lap in laps if lap.quality=="clean"]
        central=median(times) if times else None
        rows.append({"session_key":session,"driver_number":driver,"clean_laps":len(times),
                     "excluded_laps":len(laps)-len(times),"median_ms":central,
                     "median_absolute_deviation_ms":median(abs(v-central) for v in times) if times else None})
    return tuple(rows)


def breakdown(data: Dataset,result: Result) -> dict:
    """Report holdout variability by session type and anonymized event aggregates."""
    require_same_corpus(data, result.classification, result.corpus_fingerprint)
    split=split_events(data)
    rows=examples(data,split.holdout).rows
    per_kind={}
    for kind in sorted({r.kind for r in rows}):
        group=[r for r in rows if r.kind==kind]
        per_kind[kind]=metric_summary(predictions(result.candidate,group),len(group))
    event_mae=[]
    for event in sorted(split.holdout):
        group=[r for r in rows if r.meeting==event]
        report=metric_summary(predictions(result.candidate,group),len(group))
        if report["candidate"]:
            event_mae.append(report["candidate"]["mae_ms"])
    observed=driver_pace(data)
    return {"by_session_type":per_kind,
            "event_mae_ms":{"count":len(event_mae),"min":min(event_mae,default=None),
                            "median":median(event_mae) if event_mae else None,"max":max(event_mae,default=None)},
            "observed_driver_session_groups":len(observed),
            "groups_without_clean_laps":sum(r["clean_laps"]==0 for r in observed)}
