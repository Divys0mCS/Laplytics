import pytest

from app.prediction.historical.monitor import Monitor


def test_bounded_latency_and_exact_counters():
    monitor=Monitor(capacity=3)
    for i in range(10):
        monitor.record("estimated",i)
    monitor.record("out_of_domain",20)
    result=monitor.summary()
    assert result["attempts"]==11 and result["outcomes"]["estimated"]==10
    assert result["latency_window_count"]==3 and result["latency_p95_ms"]==20
    assert result["abstention_fraction"]==pytest.approx(1/11)
    with pytest.raises(ValueError):
        monitor.record("driver 11",2)
    with pytest.raises(ValueError):
        monitor.record("estimated",float("nan"))


def test_measures_operation():
    monitor=Monitor()
    assert monitor.timed(lambda:("gate_blocked",None)) is None
    assert monitor.summary()["outcomes"]["gate_blocked"]==1
