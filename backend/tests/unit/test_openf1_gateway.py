from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.services.openf1_gateway import OpenF1Gateway, ProviderBusy


def test_cache_and_rolling_request_budget():
    clock = [0.0]
    calls = []
    gateway = OpenF1Gateway(lambda endpoint, args: calls.append(args) or [], lambda: clock[0])
    for year in range(3):
        gateway.get("sessions", {"year": year})
    gateway.get("sessions", {"year": 0})
    assert len(calls) == 3
    with pytest.raises(ProviderBusy):
        gateway.get("sessions", {"year": 3})
    clock[0] = 1
    gateway.get("sessions", {"year": 3})
    assert len(calls) == 4


def test_simultaneous_identical_reads_share_one_fetch():
    entered, release = Event(), Event()
    calls = []

    def fetch(endpoint, parameters):
        calls.append(endpoint)
        entered.set()
        assert release.wait(2)
        return [{"year": 2024}]

    gateway = OpenF1Gateway(fetch)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(gateway.get, "sessions", {"year": 2024})
        assert entered.wait(2)
        second = executor.submit(gateway.get, "sessions", {"year": 2024})
        release.set()
        assert first.result() == second.result()
    assert calls == ["sessions"]


def test_failed_fetch_can_be_retried():
    results = iter([ValueError("provider error"), []])

    def fetch(*args):
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return result

    gateway = OpenF1Gateway(fetch)
    with pytest.raises(ValueError):
        gateway.get("drivers", {})
    assert gateway.get("drivers", {}) == []
