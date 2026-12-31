"""Private receipt-time replay: no future target available at prediction time.

Replays only held-out meetings and aggregates outcomes. No public producer,
provider socket, persistence, or access to the live API.
"""
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from statistics import mean

from app.prediction.historical.dataset import Dataset, Lap
from app.prediction.historical.features import causal_history, examples, split_events, vector
from app.prediction.historical.model import Result, predictions
from app.prediction.historical.monitor import Monitor
from app.prediction.historical.provenance import require_same_corpus


@dataclass(frozen=True)
class Forecast:
    target: int
    as_of: datetime
    baseline_ms: int
    recent_mean_ms: float
    estimate_ms: float


class ShadowDriver:
    def __init__(self, result: Result, kind: str, monitor: Monitor):
        self.result,self.kind,self.monitor=result,kind,monitor
        self.latest=0
        self.superseded=0
        self.reports: dict[int,Lap]={}
        self.pending: Forecast | None=None
        self.scope: tuple[int,int] | None=None
        self.last_receipt: datetime | None=None

    def apply(self, reports: tuple[Lap,...]):
        """One receipt-time batch for one driver. Return a settled pair, if any."""
        if not reports:
            raise ValueError("Empty observation batch")
        now=reports[0].available_at
        scope=(reports[0].session_key,reports[0].driver_number)
        if (self.scope is not None and scope!=self.scope or self.last_receipt is not None and now<=self.last_receipt
            or any((r.session_key,r.driver_number)!=scope or r.available_at!=now for r in reports)
            or len({r.lap_number for r in reports})!=len(reports)):
            raise ValueError("Invalid receipt-time batch")
        self.scope,self.last_receipt=scope,now
        newest=max(reports,key=lambda r:r.lap_number)
        settled=None
        if self.pending:
            actual=next((r for r in reports if r.lap_number==self.pending.target),None)
            if actual is not None:
                settled=(self.pending,actual)
                self.pending=None
            elif newest.lap_number>self.pending.target:
                self.superseded+=1
                self.pending=None
        for row in reports:
            if row.lap_number>=max(self.latest,newest.lap_number)-2:
                self.reports[row.lap_number]=row
        if newest.lap_number<=self.latest:
            self.monitor.record("stale_report",0.0)
            return settled
        self.latest=newest.lap_number
        self.reports={n:r for n,r in self.reports.items() if n>=self.latest-2}
        # If a report batch contains multiple completions, forecast only from
        # the newest checkpoint; do not forecast a target already in the batch.
        def operation():
            if not self.result.gate_passed:
                return "gate_blocked",None
            history=causal_history(self.reports,newest)
            if not history:
                return "no_clean_history",None
            estimate=self.result.candidate.estimate(vector(history),self.kind)
            if estimate is None:
                return "out_of_domain",None
            return "estimated",Forecast(self.latest+1,now,history[-1],mean(history),estimate)
        self.pending=self.monitor.timed(operation)
        return settled


def replay_holdout(data: Dataset,result: Result) -> dict:
    require_same_corpus(data, result.classification, result.corpus_fingerprint)
    split=split_events(data)
    sessions={s.session_key:s for s in data.sessions if s.meeting_key in split.holdout}
    reports=sorted((r for r in data.laps if r.session_key in sessions),
                   key=lambda r:(r.available_at,r.session_key,r.driver_number,r.lap_number))
    monitor=Monitor()
    drivers={}
    baseline_errors,recent_errors,model_errors=[],[],[]
    excluded,covered=0,0
    for key,group in groupby(reports,key=lambda r:(r.available_at,r.session_key,r.driver_number)):
        _,session,driver=key
        stream=drivers.get((session,driver))
        if stream is None:
            stream=drivers[(session,driver)]=ShadowDriver(result,sessions[session].kind,monitor)
        settled=stream.apply(tuple(group))
        if settled:
            forecast,actual=settled
            # Eligibility is evaluated after the actual report arrives.
            if actual.quality!="clean" or actual.completed_at<=forecast.as_of:
                excluded+=1
                continue
            baseline_errors.append(abs(forecast.baseline_ms-actual.duration_ms))
            recent_errors.append(abs(forecast.recent_mean_ms-actual.duration_ms))
            error=abs(forecast.estimate_ms-actual.duration_ms)
            model_errors.append(error)
            covered+=result.radius_ms is not None and error<=result.radius_ms
    monitoring = monitor.summary()
    pending = sum(s.pending is not None for s in drivers.values())
    superseded = sum(s.superseded for s in drivers.values())
    supported = len(predictions(result.candidate, examples(data, split.holdout).rows))
    return {"monitor":monitoring,"scored":len(model_errors),"excluded_after_receipt":excluded,
            "pending_at_end":pending, "superseded_unscored":superseded,
            "forecast_accounting_passed":monitoring["outcomes"]["estimated"] == len(model_errors) + excluded + pending + superseded,
            "batch_supported_examples":supported,
            "scored_fraction_of_batch_supported":len(model_errors)/supported if supported else None,
            "baseline_mae_ms":mean(baseline_errors) if baseline_errors else None,
            "recent_mean_mae_ms":mean(recent_errors) if recent_errors else None,
            "model_mae_ms":mean(model_errors) if model_errors else None,
            "interval_coverage":covered/len(model_errors) if model_errors else None}
