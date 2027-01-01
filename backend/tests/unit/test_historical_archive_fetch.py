from datetime import datetime, timedelta, timezone
import json

from io import BytesIO
from urllib.parse import urlsplit, parse_qs
import pytest

from app.live.access import LiveAccessPolicy
from app.live.staging.archive_fetch import HistoricalClient, collect, save_archive, MIN_INTERVAL
from app.live.staging.archive import load_archive

START = datetime(2025, 1, 1, tzinfo=timezone.utc)
NOW = START + timedelta(days=1)
POLICY = LiveAccessPolicy(provider_approved=True, persistence_approved=True, approval_reference="fictional test")


class Response(BytesIO):
    def __init__(self, status, data):
        super().__init__(data)
        self.status = status


class Opener:
    def __init__(self, callback):
        self.callback = callback

    def open(self, request, timeout):
        assert timeout == 15
        return self.callback(request)


def transport(*, active=False, bad_scope=False, empty=False):
    calls = []
    def respond(request):
        url = urlsplit(request.full_url)
        params = parse_qs(url.query)
        assert url.netloc == "api.openf1.org" and url.scheme == "https"
        assert "Authorization" not in request.headers
        name = url.path.rsplit("/", 1)[-1]
        calls.append(name)
        if name == "sessions":
            rows = [dict(session_key=42, meeting_key=7, session_name="Test", date_start=START.isoformat(),
                         date_end=(NOW if active else START+timedelta(minutes=2)).isoformat())]
        elif name == "drivers":
            rows = [dict(session_key=42, meeting_key=7, driver_number=n, full_name=f"Example {n}") for n in (11, 22)]
        else:
            driver = int(params["driver_number"][0])
            row = dict(session_key=42, meeting_key=7, driver_number=99 if bad_scope else driver,
                       date=(START+timedelta(seconds=2)).isoformat())
            assert "date>" in params and "date<" in params
            rows = [] if empty else [dict(row, speed=200, throttle=90, brake=0, n_gear=5, rpm=9000)
                                      if name == "car_data" else dict(row, x=10, y=20)]
        return Response(200, json.dumps(rows).encode())
    return calls, Opener(respond)


def run(mock, **kwargs):
    clock = [0.]
    def wait(seconds):
        clock[0] += seconds
    client = HistoricalClient(mock, clock=lambda: clock[0], wait=wait)
    result = collect(client, session_key=42, drivers=[11, 22], start=START, seconds=60,
                     policy=kwargs.pop("policy", POLICY), now=NOW, **kwargs)
    assert clock[0] >= (client.requests-1)*MIN_INTERVAL - 1e-8
    return result


def test_bounded_private_collection_and_round_trip(tmp_path):
    calls, mock = transport()
    config, data = run(mock)
    assert calls == ["sessions", "drivers", "car_data", "location", "car_data", "location"]
    assert config.manifest.driver_numbers == {11, 22}
    path = tmp_path/"new"
    assert save_archive(config, data, path, now=NOW) == 4
    assert len(load_archive(config, car_data=path/"car.json", location=path/"location.json", now=NOW)) == 4
    with pytest.raises(ValueError):
        save_archive(config, data, path, now=NOW)


@pytest.mark.parametrize("case", ["active", "bad_scope", "empty"])
def test_rejects_incomplete_or_wrong_provider_responses(case):
    calls, mock = transport(**{case: True})
    with pytest.raises(ValueError):
        run(mock)
    if case == "active":
        assert calls == ["sessions"]


def test_retention_confirmation_precedes_network():
    calls, mock = transport()
    with pytest.raises(ValueError):
        run(mock, policy=LiveAccessPolicy(provider_approved=True, approval_reference="test"))
    assert not calls


def test_redirect_and_resource_bound(monkeypatch):
    from app.live.staging import archive_fetch
    for status, content in ((302, b"[]"), (200, b" "*20), (200, b'[{"a":1,"a":2}]')):
        monkeypatch.setattr(archive_fetch, "MAX_RESPONSE_BYTES", 16)
        with pytest.raises(ValueError):
            HistoricalClient(Opener(lambda _: Response(status, content))).rows("sessions", {"session_key": 42})
