"""Unit tests for the destructive integration-test opt-in gate.

No database is contacted. These tests cover both the pure opt-in helper and the
actual conftest gate that reads pytest's original invocation arguments.
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config.integration_safety import (
    destructive_cleanup_opted_in,
    integration_cli_opt_in,
)
from app.config.settings import settings

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def load_conftest():
    spec = importlib.util.spec_from_file_location(
        "racepulse_conftest_under_test", CONFTEST
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def integration_configuration(monkeypatch):
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+pg8000://user:secret@localhost:5432/racepulse",
    )
    monkeypatch.setattr(
        settings,
        "test_database_url",
        "postgresql+pg8000://user:secret@localhost:5432/racepulse_test",
    )
    monkeypatch.setattr(settings, "run_integration_tests", True)
    monkeypatch.setattr(settings, "allow_test_db_reset", True)
    monkeypatch.setattr(settings, "test_database_allowlist", "")


def test_cli_flag_absent_is_not_selected():
    assert integration_cli_opt_in(()) is False


def test_explicit_cli_flag_is_selected():
    assert integration_cli_opt_in(("--run-integration",)) is True
    assert integration_cli_opt_in(("-q", "--run-integration")) is True


def test_pytest_addopts_injection_alone_is_not_selected(monkeypatch):
    # pytest's merged option namespace would be True for
    # PYTEST_ADDOPTS=--run-integration, but invocation_params.args is empty.
    monkeypatch.setenv("PYTEST_ADDOPTS", "--run-integration")

    assert integration_cli_opt_in(()) is False
    assert destructive_cleanup_opted_in(()) is False


def test_conftest_gate_reads_original_invocation_args_not_getoption():
    module = load_conftest()

    injected = SimpleNamespace(
        invocation_params=SimpleNamespace(args=()),
        getoption=lambda *args, **kwargs: True,
    )
    explicit = SimpleNamespace(
        invocation_params=SimpleNamespace(args=("--run-integration",)),
        getoption=lambda *args, **kwargs: False,
    )

    assert module._integration_selected(injected) is False
    assert module._integration_selected(explicit) is True


def test_missing_environment_opt_in_is_not_selected(monkeypatch):
    monkeypatch.setattr(settings, "run_integration_tests", False)

    assert destructive_cleanup_opted_in(("--run-integration",)) is False


def test_false_reset_opt_in_is_not_selected(monkeypatch):
    monkeypatch.setattr(settings, "allow_test_db_reset", False)

    assert destructive_cleanup_opted_in(("--run-integration",)) is False


def test_all_required_opt_ins_are_selected():
    assert destructive_cleanup_opted_in(("--run-integration",)) is True
