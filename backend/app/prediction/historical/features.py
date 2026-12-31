"""Chronological event isolation and point-in-time historical pace features."""
from dataclasses import dataclass
from datetime import datetime
from statistics import mean

from app.prediction.historical.dataset import Dataset, Lap, Session

FEATURES = ("last_ms", "recent_mean_ms", "last_minus_mean_ms", "recent_count")
MIN_EVENTS = 12


@dataclass(frozen=True)
class Partition:
    train: frozenset[int]
    calibration: frozenset[int]
    holdout: frozenset[int]


def split_events(data: Dataset) -> Partition:
    bounds = {}
    event_of = {s.session_key:s.meeting_key for s in data.sessions}
    for s in data.sessions:
        lo,hi=bounds.get(s.meeting_key,(s.starts_at,s.ends_at))
        bounds[s.meeting_key]=(min(lo,s.starts_at),max(hi,s.ends_at))
    for lap in data.laps:
        key=event_of[lap.session_key]
        lo,hi=bounds[key]
        bounds[key]=(lo,max(hi,lap.available_at))
    ordered=sorted(bounds,key=lambda k:bounds[k][0])
    if len(ordered)<MIN_EVENTS or len({v[0] for v in bounds.values()})!=len(ordered):
        raise ValueError("Need at least twelve distinct event windows")
    a,b=len(ordered)*6//10,len(ordered)*8//10
    groups=[frozenset(ordered[:a]),frozenset(ordered[a:b]),frozenset(ordered[b:])]
    for left,right in zip(groups,groups[1:]):
        if max(bounds[k][1] for k in left)>=min(bounds[k][0] for k in right):
            raise ValueError("Overlapping event partitions or delayed reports")
    return Partition(*groups)


def causal_history(reports: dict[int,Lap], last: Lap) -> tuple[int,...]:
    """At last.available_at, take at most three consecutive clean reports."""
    times=[]
    for number in range(last.lap_number,last.lap_number-3,-1):
        row=reports.get(number)
        if (row is None or row.session_key!=last.session_key or row.driver_number!=last.driver_number
            or row.quality!="clean" or row.completed_at>last.completed_at or row.available_at>last.available_at):
            break
        times.append(row.duration_ms)
    return tuple(reversed(times))


def vector(history: tuple[int,...]) -> tuple[float,...]:
    if not 1<=len(history)<=3:
        raise ValueError("Require one to three contiguous clean observed laps")
    recent=mean(history)
    return float(history[-1]),float(recent),float(history[-1]-recent),float(len(history))


@dataclass(frozen=True)
class Example:
    meeting: int
    session: int
    driver: int
    kind: str
    target_lap: int
    as_of: datetime
    features: tuple[float,...]
    target_ms: int


@dataclass(frozen=True)
class Examples:
    rows: tuple[Example,...]
    considered: int
    excluded_quality: int
    excluded_history: int
    excluded_late: int


def examples(data: Dataset, meetings: frozenset[int]) -> Examples:
    sessions={s.session_key:s for s in data.sessions if s.meeting_key in meetings}
    streams={}
    for lap in data.laps:
        if lap.session_key in sessions:
            streams.setdefault((lap.session_key,lap.driver_number),{})[lap.lap_number]=lap
    rows=[]
    quality,history,late=0,0,0
    for (session,driver),reports in sorted(streams.items()):
        meta=sessions[session]
        for number,target in sorted(reports.items()):
            if target.quality!="clean":
                quality+=1
                continue
            previous=reports.get(number-1)
            if previous is None:
                history+=1
                continue
            if previous.available_at>=target.completed_at:
                late+=1
                continue
            prior=causal_history(reports,previous)
            if not prior:
                history+=1
                continue
            rows.append(Example(meta.meeting_key,session,driver,meta.kind,number,
                                previous.available_at,vector(prior),target.duration_ms))
    return Examples(tuple(rows),len(rows)+quality+history+late,quality,history,late)
