import asyncio

import pytest

from app.live.staging.offline_acceptance import verify_adapter_parity
from app.live.staging.soak_source import SoakSpec


def test_offline_adapter_parity_rejects_invalid_and_preserves_scope():
    result = asyncio.run(verify_adapter_parity(SoakSpec(11, 4, 2, (3, 8))))
    assert result["passed"] and result["observations_match"]
    assert not result["provider_connection_verified"] and not result["production_live_enabled"]
    for item in result["adapters"]:
        assert item["normalized_inputs"] == 168
        assert sum(item["counts"].values()) + item["buffer"]["discarded"] == 168
        assert item["gap_resets"] == 2
        assert item["buffer"]["overflow"] == 0
        assert item["injected"] == {"duplicates": 2, "conflicts": 2, "stale": 2, "invalid": 2}
        assert item["violations"] == []


def test_offline_acceptance_is_bounded():
    for spec in (SoakSpec(5), SoakSpec(121), SoakSpec(10, real_time=True)):
        with pytest.raises(ValueError):
            asyncio.run(verify_adapter_parity(spec))
