from dataclasses import replace

import pytest

from app.prediction.dataset import fixture_dataset
from app.prediction.features import examples, vector


def test_target_and_future_do_not_change_earlier_features():
    rows = fixture_dataset()[:8]
    original = examples(rows)
    changed = examples((*rows[:1], replace(rows[1], duration_ms=30000), *rows[2:]))
    assert original[0].features == changed[0].features
    assert original[0].target_ms != changed[0].target_ms
    assert original[1].features != changed[1].features
    assert original[0].target_lap == 2


def test_window_is_bounded_and_sessions_isolated():
    assert vector([18000, 19000, 20000, 21000]) == (21000, 20000, 1000, 3)
    data = examples(fixture_dataset())
    assert len(data) == 1120
    assert all(row.features[-1] == 1 for row in data if row.target_lap == 2)


@pytest.mark.parametrize("history", [[], [True], [0], [float("inf")]])
def test_invalid_history(history):
    with pytest.raises(ValueError):
        vector(history)
