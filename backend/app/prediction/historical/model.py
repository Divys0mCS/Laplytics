"""Fit a fixed residual Ridge candidate; evaluate only an untouched holdout.

The candidate exists only in offline memory. No public serving or artifact upload.
"""
from dataclasses import dataclass, asdict
from math import ceil, isfinite
from statistics import mean
from typing import Sequence

from app.prediction.historical.dataset import Dataset
from app.prediction.historical.features import Example, Examples, FEATURES, examples, split_events
from app.prediction.historical.provenance import corpus_fingerprint
from app.prediction.evaluation import evaluate
from app.prediction.features import Example as MetricExample

COVERAGE=.9
MIN_EVAL=100
MIN_DOMAIN_FRACTION=.8
SCALE=(1000.,1000.,1000.,1.)


@dataclass(frozen=True)
class Candidate:
    weights: tuple[float,...]
    intercept: float
    domain: tuple[tuple[float,float],...]
    session_kinds: frozenset[str]

    def estimate(self, features: tuple[float,...], kind: str) -> float | None:
        if (kind not in self.session_kinds or len(features)!=len(FEATURES)
            or not all(isfinite(v) and lo<=v<=hi for v,(lo,hi) in zip(features,self.domain))):
            return None
        value=features[0]+sum(w*v for w,v in zip(self.weights,features))+self.intercept
        return value if isfinite(value) and 10000<=value<=600000 else None


@dataclass(frozen=True)
class Result:
    candidate: Candidate
    radius_ms: float | None
    gate_passed: bool
    classification: str
    corpus_fingerprint: str
    report: dict


def fit(rows: Sequence[Example]) -> Candidate:
    if len(rows)<MIN_EVAL:
        raise ValueError("Insufficient training examples")
    # Import only in explicit offline model training; serving stays unchanged.
    import numpy as np
    from sklearn.linear_model import Ridge
    x=np.array([r.features for r in rows])
    scale=np.array(SCALE)
    y=np.array([r.target_ms-r.features[0] for r in rows])
    fitted=Ridge(alpha=1.0).fit(x/scale,y)
    return Candidate(tuple(float(w) for w in fitted.coef_/scale),float(fitted.intercept_),
                     tuple((float(lo),float(hi)) for lo,hi in zip(x.min(axis=0),x.max(axis=0))),
                     frozenset(r.kind for r in rows))


def predictions(candidate: Candidate, rows: Sequence[Example]):
    return [(r,p) for r in rows if (p:=candidate.estimate(r.features,r.kind)) is not None]


def metric_summary(pairs, total):
    if not pairs:
        return {"eligible":0,"total":total,"fraction":0.0,"baseline":None,"candidate":None}
    samples=[MetricExample(str(r.session),r.driver,r.target_lap,r.features,r.target_ms) for r,_ in pairs]
    return {"eligible":len(pairs),"total":total,"fraction":len(pairs)/total,
            "baseline":asdict(evaluate(samples,[r.features[0] for r,_ in pairs])),
            "candidate":asdict(evaluate(samples,[p for _,p in pairs]))}


def qualify(data: Dataset) -> Result:
    split=split_events(data)
    train,cal,test=(examples(data,group) for group in (split.train,split.calibration,split.holdout))
    model=fit(train.rows)
    calibration=predictions(model,cal.rows)
    heldout=predictions(model,test.rows)
    cal_metrics=metric_summary(calibration,len(cal.rows))
    test_metrics=metric_summary(heldout,len(test.rows))
    errors=sorted(abs(p-r.target_ms) for r,p in calibration)
    index=ceil((len(errors)+1)*COVERAGE)-1
    radius=errors[index] if errors and 0<=index<len(errors) else None
    coverage=(sum(abs(p-r.target_ms)<=radius for r,p in heldout)/len(heldout)
              if heldout and radius is not None else None)
    reasons=[]
    for label,metrics in (("calibration",cal_metrics),("holdout",test_metrics)):
        if metrics["eligible"]<MIN_EVAL or metrics["fraction"]<MIN_DOMAIN_FRACTION:
            reasons.append(label+"_insufficient_domain_support")
        if not metrics["candidate"] or metrics["candidate"]["mae_ms"]>=metrics["baseline"]["mae_ms"]:
            reasons.append(label+"_baseline_not_beaten")
    if coverage is None or coverage<.8:
        reasons.append("holdout_interval_coverage_insufficient")
    def counts(group: Examples):
        return {"considered":group.considered,"examples":len(group.rows),
                "excluded_quality":group.excluded_quality,"excluded_history":group.excluded_history,
                "excluded_late":group.excluded_late}
    fingerprint = corpus_fingerprint(data)
    report={"classification":data.classification,"corpus_fingerprint":fingerprint,"model":"historical-residual-ridge-v1",
            "partition_event_counts":[len(split.train),len(split.calibration),len(split.holdout)],
            "train":counts(train),"calibration":counts(cal)|cal_metrics,"holdout":counts(test)|test_metrics,
            "interval":{"nominal_coverage":COVERAGE,"radius_ms":radius,"holdout_coverage":coverage},
            "research_gate_passed":not reasons,"gate_reasons":reasons,"production_approved":False,
            "scope":"conditional on clean target reports and in-domain histories"}
    return Result(model,radius,not reasons,data.classification,fingerprint,report)
