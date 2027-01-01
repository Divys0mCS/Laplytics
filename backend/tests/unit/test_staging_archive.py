"""Fictional records test archive mechanics only (not actual provider validation)."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.live.access import SourceMode
from app.live.staging.config import REPLAY_SOURCE, StageConfig, replay_config
from app.live.staging.archive import load_archive
from scripts.prepare_replay_manifest import prepare


@pytest.fixture
def replay_files(tmp_path):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    manifest = prepare([dict(session_key=42, meeting_key=7, session_name="Fictional test",
                            date_start=start.isoformat(), date_end=end.isoformat())],
                       [dict(session_key=42, driver_number=11, full_name="Example Driver")], 42)
    file = tmp_path / "manifest.json"
    file.write_text(manifest.model_dump_json())
    config = replay_config(file, confirm_private_authorization=True,
                           env={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "test only"})
    row = dict(session_key=42, meeting_key=7, driver_number=11, date=start.isoformat())
    car = tmp_path / "car.json"
    location = tmp_path / "location.json"
    car.write_text(json.dumps([dict(row, speed=200, throttle=100, brake=0, n_gear=6, rpm=10000),
                              dict(row, date=(start + timedelta(seconds=2)).isoformat(), speed=210)]))
    location.write_text(json.dumps([dict(row, date=(start + timedelta(seconds=1)).isoformat(), x=10, y=20)]))
    return config, file, car, location


def test_archive_is_ordered_and_never_fabricates_availability(replay_files):
    config, _, car, loc = replay_files
    packets = load_archive(config, car_data=car, location=loc)
    assert [p.topic for p in packets] == ["v1/car_data", "v1/location", "v1/car_data"]
    assert packets[0].observed_at.year == 2025
    assert "payload" not in repr(packets[0])
    assert len(packets) == 3


def test_replay_requires_reference_completed_scope_no_token(replay_files):
    config, file, *_ = replay_files
    with pytest.raises(ValueError):
        replay_config(file, confirm_private_authorization=False)
    with pytest.raises(ValueError):
        replay_config(file, confirm_private_authorization=True, env={})
    with pytest.raises(ValueError):
        config.require(now=config.manifest.session.ends_at + timedelta(minutes=29))
    config.require(now=config.manifest.session.ends_at + timedelta(minutes=30))
    with pytest.raises(ValueError):
        StageConfig(config.manifest, SourceMode.REPLAY, config.policy, token="not-used").require()
    assert config.manifest.session.source == REPLAY_SOURCE


@pytest.mark.parametrize("replacement", [
    "[]", "{}", "[null]", '[{"speed":NaN}]', '[{"speed":1,"speed":2}]',
    '[{"session_key":43,"meeting_key":7,"driver_number":11}]',
])
def test_archive_rejects_malformed_or_wrong_scope(replay_files, replacement):
    config, _, car, loc = replay_files
    car.write_text(replacement)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)


def test_archive_resource_limits(replay_files, monkeypatch):
    config, _, car, loc = replay_files
    from app.live.staging import archive
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 10)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 100000)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_ROWS", 2)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_ROWS", 10)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_SPAN_SECONDS", 1)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)


def test_playback_keeps_source_spacing_and_distinct_delivery(replay_files):
    import asyncio
    from app.live.staging.archive import ArchivedReplay
    from app.live.staging.normalize import normalize_packet

    config, _, car, loc = replay_files
    source = ArchivedReplay(load_archive(config, car_data=car, location=loc), speed=2)
    tick = [0.0]
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    async def sleep(duration):
        tick[0] += duration

    async def collect():
        return [normalize_packet(packet, config.manifest) async for packet in source.packets(
            clock=lambda: tick[0], sleep=sleep, utcnow=lambda: now + timedelta(seconds=tick[0]))]
    outputs = asyncio.run(collect())
    assert [o.received_at for o in outputs] == [now + timedelta(seconds=s) for s in (0, .5, 1)]
    assert all(o.observed_at.year == 2025 for o in outputs)
    assert tick[0] == 1


def test_replay_readiness_distinct_from_provider(replay_files):
    from app.live.staging.state import StageState
    from app.live.staging.transport import Packet
    from app.live.staging.research_gate import research_status

    config, _, car, loc = replay_files
    packets = load_archive(config, car_data=car, location=loc)
    state = StageState(config)
    state.report.status = "streaming"
    now = datetime.now(timezone.utc)
    for packet in packets[:2]:
        state.consume(Packet(packet.topic, packet.payload, now))
    quality = state.diagnostics(now=now)["operational"]
    assert quality["classification"] == "private_historical_replay"
    assert quality["ready_for_private_viewing"]
    assert not any(quality[key] for key in ("provider_connection_verified", "production_live_enabled", "real_ml_enabled"))
    assert state.snapshot(11, now=now)["drivers"][0]["car"]["observed_at"].startswith("2025")
    assert not state.diagnostics(now=now + timedelta(seconds=6))["operational"]["ready_for_private_viewing"]
    assert research_status(state)["training_eligible"] == 0
    with pytest.raises(ValueError):
        state.consume(Packet("v1/laps", b"{}", now))
    row = json.loads(packets[-1].payload)
    row["date"] = (packets[-1].observed_at + timedelta(seconds=20)).isoformat()
    state.consume(Packet("v1/car_data", json.dumps(row).encode(), now))
    assert not state.diagnostics(now=now)["operational"]["ready_for_private_viewing"]


def test_replay_cli_and_real_stage_websocket(replay_files, monkeypatch):
    from fastapi.testclient import TestClient
    from scripts.run_live_stage import main

    _, file, car, loc = replay_files
    monkeypatch.setenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", "test-only")
    launched = []
    monkeypatch.setattr("scripts.run_live_stage.uvicorn.run", lambda app, **kw: launched.append((app, kw)))
    args = ["--mode", "replay", "--manifest", str(file), "--car-data", str(car),
            "--location", str(loc), "--replay-speed", "10"]
    with pytest.raises(SystemExit):
        main(args)
    main(args + ["--confirm-private-authorization"])
    app, kw = launched[0]
    assert kw["host"] == "127.0.0.1" and kw["proxy_headers"] is False
    base = "http://127.0.0.1:8765"
    with TestClient(app, base_url=base, client=("127.0.0.1", 40000)) as client:
        assert client.get("/api/stage/manifest").json()["mode"] == "replay"
        assert client.get("/api/stage/manifest", headers={"origin": "https://wrong.example"}).status_code == 403
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",
                                      headers={"origin": base}) as ws:
            for _ in range(6):
                row = ws.receive_json()
                if row["status"] == "completed":
                    break
            assert row["status"] == "completed" and row["mode"] == "replay"
            assert row["diagnostics"]["received"] == 3 and row["diagnostics"]["invalid"] == 0
            assert row["trace"][0]["observed_at"].startswith("2025")
            assert row["research"]["training_eligible"] == 0
        assert client.get("/api/stage/ready").status_code == 503
