import asyncio
import pytest
from app.config.settings import settings
from scripts.run_live_fixture import run, test_database_sink as build_test_sink


def test_complete_fixture_twice():
    result=asyncio.run(run())
    assert result["mode"]=="synthetic fixture" and result["persistent"] is False
    assert result["runs"][0]["stats"]["inserted"]==6
    assert result["runs"][0]["stats"]["duplicates"]==1
    assert result["runs"][1]["stats"]["inserted"]==0
    assert result["runs"][1]["stats"]["duplicates"]==7


def test_persistence_refuses_non_test_environment(monkeypatch):
    monkeypatch.setattr(settings,"environment","production")
    with pytest.raises(ValueError,match="ENVIRONMENT=test"):
        build_test_sink(None)
