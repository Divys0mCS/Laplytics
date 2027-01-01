import os
import subprocess
import sys

import pytest

from app.config.settings import Settings, validate_runtime_settings
from scripts.serve_historical import server_options


def config(**kwargs):
    values = dict(database_url="postgresql+pg8000://user:private@localhost/db",
                  environment="production", secret_key="0123456789abcdef"*4,
                  allow_test_db_reset=False, run_integration_tests=False,
                  cors_origins="https://laplytics.example")
    return Settings(_env_file=None, **(values | kwargs))


@pytest.mark.parametrize("overrides", [
    {"secret_key": ""}, {"secret_key": "a"*64}, {"secret_key": "short"},
    {"debug": True}, {"enable_live_fixture": True}, {"allow_test_db_reset": True},
    {"run_integration_tests": True}, {"database_url": "sqlite:///local.db"},
    {"cors_origins": "*"}, {"cors_origins": "https://user:pass@example.com"},
    {"cors_origins": "https://example.com/path"}, {"cors_origins": "https://example.com:bad"},
])
def test_production_runtime_fails_closed(overrides):
    with pytest.raises(ValueError):
        validate_runtime_settings(config(**overrides))


def test_single_bounded_server_and_check_only():
    options = server_options(config(), {"PORT": "8123", "WEB_CONCURRENCY": "12"})
    assert options["workers"] == 1 and options["port"] == 8123
    assert options["limit_concurrency"] == 64 and options["ws_max_queue"] == 1
    assert not options["proxy_headers"] and not options["access_log"]


@pytest.mark.parametrize("port", ["", "0", "-1", "65536", "80", " 8000", "123456"])
def test_invalid_launcher_port(port):
    with pytest.raises(ValueError):
        server_options(config(), {"PORT": port})


def test_import_guard_rejects_invalid_real_startup():
    result = subprocess.run([sys.executable, "-c", "import app.config.settings"],
                            env=os.environ | {"ENVIRONMENT":"production","SECRET_KEY":"private-short",
                            "DEBUG":"false","ENABLE_LIVE_FIXTURE":"false","RUN_INTEGRATION_TESTS":"false",
                            "ALLOW_TEST_DB_RESET":"false"},
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "Production SECRET_KEY" in result.stderr
    assert "private-short" not in result.stdout + result.stderr
