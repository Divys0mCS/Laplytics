from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.live.staging.experiment_features import extended_vector, prepare_experiment, validate_dataset, FEATURE_NAMES_V2
from app.live.staging.research_features import CarPoint, extract_windows
from test_experiment_scope import fixture_scopes, AUTH, FIXTURE_ENV


def test_extended_features_ignore_future_rows_and_measure_recent_motion():
    start = datetime(2025,1,1,tzinfo=timezone.utc)
    points = tuple(CarPoint(start+timedelta(seconds=i),100+2*i,50+i,i%2==0,4+i//4,9000+i) for i in range(8))
    window = extract_windows(11,points)[0]
    before = extended_vector(window,points)
    mutated = tuple(replace(p,speed=399,throttle=0) if p.at>window.anchor else p for p in points)
    assert extended_vector(window,mutated)==before
    assert len(before)==len(FEATURE_NAMES_V2)==16
    assert before[10]==2


def test_full_session_role_split_and_chunk_boundary_labels(tmp_path):
    scopes = fixture_scopes(tmp_path)
    data, report = prepare_experiment(scopes,authority=AUTH,confirm_private_authorization=True,env=FIXTURE_ENV)
    counts = validate_dataset(data)
    assert all(count >= 80 for count in counts.values())
    assert report["chunk_boundary_windows_dropped"]
    assert {r.circuit_key for r in data.partition("train")}.isdisjoint(r.circuit_key for r in data.partition("test"))
    for row in data.examples:
        assert row.feature_start <= row.anchor < row.target_time
        assert (row.feature_start.second//20)==(row.target_time.second//20)
    bad = replace(data,examples=data.examples+(replace(data.examples[0],role="test",driver=99),))
    with pytest.raises(ValueError,match="leakage"):
        validate_dataset(bad)
