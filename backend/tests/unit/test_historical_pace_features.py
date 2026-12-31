from datetime import datetime,timedelta,timezone
from random import Random

import pytest

from app.prediction.historical.dataset import Dataset, Session, Lap
from app.prediction.historical.features import examples, split_events, causal_history


def research_fixture():
    rng=Random(41)
    origin=datetime(2024,1,1,tzinfo=timezone.utc)
    sessions,laps=[],[]
    for meeting in range(1,21):
        start=origin+timedelta(days=meeting*7)
        for kind,index in (("practice",0),("race",1)):
            ts=start+timedelta(days=index)
            key=meeting*10+index
            sessions.append(Session(meeting_key=meeting,session_key=key,kind=kind,starts_at=ts,
                                    ends_at=ts+timedelta(hours=2),drivers=(1,2,3,4)))
            for driver in (1,2,3,4):
                t=ts
                pace=80000+driver*2000+rng.randrange(-1500,1500)
                for n in range(1,13):
                    duration=round(pace+rng.gauss(0,400)+n*50)
                    t+=timedelta(milliseconds=duration)
                    laps.append(Lap(session_key=key,driver_number=driver,lap_number=n,
                                    completed_at=t,available_at=t+timedelta(seconds=1),
                                    duration_ms=duration,quality="clean"))
    return Dataset(version="historical-pace-v1",classification="test_fixture",source="fixture:research",
                   authorization_reference="original deterministic tests",sessions=tuple(sessions),laps=tuple(laps))


def test_split_and_causal_examples():
    dataset=research_fixture()
    split=split_events(dataset)
    assert [len(s) for s in (split.train,split.calibration,split.holdout)]==[12,4,4]
    assert not split.train&split.holdout
    train=examples(dataset,split.train)
    assert len(train.rows)==1056 and train.excluded_history==96
    assert all(r.features[-1]==1 for r in train.rows if r.target_lap==2)
    target=dataset.laps[1]
    changed=target.model_copy(update={"duration_ms":120000})
    other=dataset.model_copy(update={"laps":(dataset.laps[0],changed,*dataset.laps[2:])})
    a=examples(dataset,split.train).rows[0]
    b=examples(other,split.train).rows[0]
    assert a.features==b.features and a.target_ms!=b.target_ms


def test_unknown_pit_missing_and_late_report_break_history():
    data=research_fixture()
    first,second,third=data.laps[:3]
    prior={1:first.model_copy(update={"quality":"pit"}),2:second}
    assert causal_history(prior,second)==(second.duration_ms,)
    prior[1]=first.model_copy(update={"available_at":third.available_at})
    assert causal_history(prior,second)==(second.duration_ms,)
    assert causal_history({2:second},second)==(second.duration_ms,)
    delayed=first.model_copy(update={"available_at":second.completed_at})
    changed=data.model_copy(update={"laps":(delayed,*data.laps[1:])})
    assert examples(changed,split_events(changed).train).excluded_late==1


def test_overlap_rejected():
    data=research_fixture()
    split=split_events(data)
    lap=next(r for r in data.laps if r.session_key//10==max(split.train))
    late=lap.model_copy(update={"available_at":data.sessions[-1].ends_at})
    changed=data.model_copy(update={"laps":tuple(late if r==lap else r for r in data.laps)})
    with pytest.raises(ValueError,match="Overlapping"):
        split_events(changed)
