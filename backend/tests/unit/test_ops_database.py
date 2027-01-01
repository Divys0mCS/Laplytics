import ssl

from app.config.settings import settings
from app.database.connection import engine
from app.database.connection_args import get_connect_args


def test_pool_is_bounded_and_parameters_redacted():
    assert engine.pool.size() == 4
    assert engine.pool._max_overflow == 2
    assert engine.pool.timeout() == 3
    assert engine.pool._recycle == 300
    assert engine.pool._pre_ping
    assert engine.hide_parameters


def test_production_tls_verifies_certificate_and_hostname(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    args = get_connect_args()
    context = args["ssl_context"]
    assert isinstance(context, ssl.SSLContext)
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert args["timeout"] == 10
    assert args["startup_params"] == {"statement_timeout": "8000", "lock_timeout": "3000"}


def test_migration_has_separate_budget_and_verified_tls(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    args = get_connect_args(migration=True)
    assert args["timeout"] == 60 and "startup_params" not in args
    assert args["ssl_context"].check_hostname


def test_local_database_preserves_tls_negotiation(monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    assert "ssl_context" not in get_connect_args()
