import pytest

from app.prediction.evaluation import evaluate, persistence
from app.prediction.features import Example


def test_persistence_and_millisecond_metrics():
    samples = [Example("a", 1, 2, (18000, 18000, 0, 1), 18100),
               Example("b", 2, 2, (19000, 19000, 0, 1), 18800)]
    assert persistence(samples) == [18000, 19000]
    metrics = evaluate(samples, persistence(samples))
    assert metrics.count == 2 and metrics.mae_ms == 150
    assert metrics.rmse_ms == pytest.approx(158.113883)


def test_invalid_metrics():
    sample = Example("a", 1, 2, (18000, 18000, 0, 1), 18100)
    for predictions in ([], [float("nan")], [1, 2]):
        with pytest.raises(ValueError):
            evaluate([sample], predictions)
