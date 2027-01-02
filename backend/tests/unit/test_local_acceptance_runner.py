"""Exercise the acceptance orchestration without running external commands."""
import subprocess

from scripts import run_local_acceptance as suite


def test_offline_runner_covers_all_acceptance_and_strips_secrets(monkeypatch):
    monkeypatch.setenv("DATABASE_URL","postgresql+pg8000://test:test@localhost:5432/guard")
    monkeypatch.setenv("TEST_DATABASE_URL","postgresql+pg8000://test:test@localhost:5432/racepulse_test")
    monkeypatch.setenv("SECRET_KEY","fictional-test")
    monkeypatch.setenv("OPENF1_USERNAME","not-a-real-username")
    monkeypatch.setenv("OPENF1_PASSWORD","not-a-real-password")
    calls=[]
    monkeypatch.setattr(subprocess,"run",lambda cmd,**kw:calls.append((cmd,kw)))
    assert suite.main([])==0
    assert len(calls)==11
    assert any(cmd[-1].endswith("pitwall_theme_browser.py") for cmd,_ in calls)
    assert any(cmd[-2].endswith("private_history_batch_browser.py") and cmd[-1]=="--fixture"
               for cmd,_ in calls)
    assert all("OPENF1_PASSWORD" not in kw["env"] and kw["env"]["INGESTION_MODE"]=="replay" for _,kw in calls)
    assert any(kw["env"]["REPLAY_TEST_CHUNKED"]=="true" for _,kw in calls)
    assert any(kw["env"]["LIVE_INGESTION_SOURCE"]=="signalr_fixture" for _,kw in calls)
    assert all(kw["env"]["ALLOW_TEST_DB_RESET"]=="false" for _,kw in calls)
    assert suite.main(["--no-browser"])==0


def test_integration_is_explicit_and_separate_from_unit_and_browser(monkeypatch):
    monkeypatch.setenv("DATABASE_URL","postgresql+pg8000://test:test@localhost:5432/guard")
    monkeypatch.setenv("TEST_DATABASE_URL","postgresql+pg8000://test:test@localhost:5432/racepulse_test")
    monkeypatch.setenv("SECRET_KEY","fictional-test")
    monkeypatch.setenv("RUN_INTEGRATION_TESTS","1")
    monkeypatch.setenv("ALLOW_TEST_DB_RESET","true")
    calls=[]
    monkeypatch.setattr(subprocess,"run",lambda cmd,**kw:calls.append((cmd,kw)))
    assert suite.main(["--integration","--no-browser"])==0
    assert calls[0][1]["env"]["ALLOW_TEST_DB_RESET"]=="false"
    assert "--run-integration" in calls[1][0]
    assert calls[1][1]["env"]["ALLOW_TEST_DB_RESET"]=="true"
