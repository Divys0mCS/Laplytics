from datetime import timedelta
import json

import pytest

from scripts import prepare_live_manifest as manifest_cli
from scripts import validate_live_provider as validation_cli
from test_staging_config import stage_manifest


def test_self_test_cli_cannot_contact_provider(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Provider access attempted")
    monkeypatch.setattr(validation_cli, "provider_config", forbidden)
    assert validation_cli.main(["--self-test"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["self_test_passed"] and not output["provider_connection_verified"]
    for argv in ([], ["--self-test", "--manifest", "private.json"], ["--manifest", "local.json"]):
        with pytest.raises(SystemExit) as exc:
            validation_cli.main(argv)
        assert exc.value.code == 2


def test_provider_preflight_never_calls_network(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Network validator invoked during preflight")
    monkeypatch.setattr(validation_cli, "validate_provider", forbidden)
    monkeypatch.setattr(validation_cli, "provider_config", lambda *a, **k: object())
    monkeypatch.setattr(validation_cli, "preflight", lambda *a, **k: {"ready_for_connection_attempt": True})
    # Do not require optional client package in the unit suite.
    import sys
    from types import ModuleType
    for name in ("paho", "paho.mqtt", "paho.mqtt.client"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    flags = ["--manifest", "private.json", "--confirm-private-authorization",
             "--confirm-aggregate-validation", "--confirm-clock-synchronized", "--preflight-only"]
    assert validation_cli.main(flags) == 0
    assert json.loads(capsys.readouterr().out)["ready_for_connection_attempt"]


def test_manifest_build_is_local_explicit_and_preserves_no_overwrite(tmp_path, monkeypatch):
    manifest = stage_manifest()
    session = manifest.session
    sessions = [{"session_key": session.session_key, "meeting_key": session.meeting_key,
                 "session_name": session.name, "date_start": session.starts_at.isoformat(),
                 "date_end": session.ends_at.isoformat()}]
    drivers = [{"session_key": session.session_key, "driver_number": 11, "full_name": "Example driver"}]
    result = manifest_cli.prepare(sessions, drivers, session.session_key, now=session.starts_at)
    assert result.session.source == "openf1:live-v1"
    with pytest.raises(ValueError):
        manifest_cli.prepare(sessions, drivers, session.session_key, now=session.ends_at)
    repo = tmp_path / "repo"
    private = repo / "backend" / "data" / "private"
    monkeypatch.setattr(manifest_cli, "REPO", repo)
    monkeypatch.setattr(manifest_cli, "PRIVATE", private)
    output = private / "current.json"
    manifest_cli.write_private(result, output)
    assert output.is_file()
    assert json.loads(output.read_text())["session"]["session_key"] == session.session_key
    with pytest.raises(FileExistsError):
        manifest_cli.write_private(result, output)
    with pytest.raises(ValueError):
        manifest_cli.write_private(result, repo / "leak.json")


def test_metadata_bounds_duplicate_key_and_no_confirmation(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('[{"session_key":1,"session_key":2}]')
    with pytest.raises(ValueError):
        manifest_cli.read_metadata(path)
    path.write_text("[]")
    with pytest.raises(ValueError):
        manifest_cli.read_metadata(path)
    with pytest.raises(SystemExit) as exc:
        manifest_cli.main(["--sessions", str(path), "--drivers", str(path), "--session-key", "42",
                           "--output", str(tmp_path / "manifest.json")])
    assert exc.value.code == 2


def test_provider_config_failure_never_echoes_credentials(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise ValueError("secret-token-or-manifest-private")
    monkeypatch.setattr(validation_cli, "provider_config", fail)
    flags = ["--manifest", "private.json", "--confirm-private-authorization",
             "--confirm-aggregate-validation", "--confirm-clock-synchronized"]
    with pytest.raises(SystemExit) as exc:
        validation_cli.main(flags)
    assert exc.value.code == 2
    assert "secret-token" not in capsys.readouterr().err
