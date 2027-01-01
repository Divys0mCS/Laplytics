from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.live.staging.research_features import (CarPoint, FEATURE_NAMES, ResearchAuthority,
                                                archive_features, extract_windows)
from app.live.staging.corpus import load_sample
from test_replay_corpus import make_sample, ENV


def example_points():
    start = datetime(2025,1,1,tzinfo=timezone.utc)
    return tuple(CarPoint(start+timedelta(seconds=t), 100+t, 80, False, 5, 9000) for t in range(12))


def test_features_are_causal_and_unit_preserving():
    points = example_points()
    windows = extract_windows(11, points)
    first = windows[0]
    assert first.start == points[0].at and first.anchor == points[4].at
    assert first.samples == 5 and first.vector == (104,102,4,1,80,0,5,9000)
    assert len(first.vector) == len(FEATURE_NAMES)
    altered = points[:-1]+(replace(points[-1], speed=400),)
    assert extract_windows(11, altered)[:-1] == windows[:-1]


def test_missing_values_and_source_gaps_not_imputed():
    points = example_points()
    altered = (points[0], replace(points[1], rpm=None), *points[2:])
    assert all(w.start > points[1].at for w in extract_windows(11, altered))
    gap = points[:3]+points[6:]
    assert not any(w.start < points[3].at < w.anchor for w in extract_windows(11, gap))
    with pytest.raises(ValueError):
        extract_windows(11, (points[1], points[0]))


def test_archive_features_require_training_rights_before_loading(tmp_path):
    sample = make_sample(tmp_path, 0)
    config, packets = load_sample(sample, confirm_private_authorization=True, env=ENV)
    with pytest.raises(ValueError):
        archive_features(config, packets, authority=ResearchAuthority())
    with pytest.raises(ValueError):
        archive_features(config, packets, authority=ResearchAuthority(confirmed_training=True))
    series, windows = archive_features(config, packets, authority=ResearchAuthority(fictional_self_test=True))
    assert len(series) == 2 and windows
