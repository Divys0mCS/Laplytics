import asyncio

import pytest

from app.live.staging.archive_benchmark import benchmark_ingestion, benchmark_websocket, latency_summary
from test_historical_archive_quality import dataset


def test_instrumented_ingestion_counts_and_allocations(tmp_path):
    config, packets = dataset(tmp_path)
    result = benchmark_ingestion(config, packets)
    assert result["accepted"] == result["records"] == 48
    assert result["peak_traced_python_bytes"] > 0
    assert result["instrumented_records_per_second"] > 0
    assert result["rss_measured"] is False


def test_actual_loopback_delivery(tmp_path):
    config, packets = dataset(tmp_path)
    result = asyncio.run(benchmark_websocket(config, packets, driver=11, reference=22))
    assert result["completed"] and result["records_received"] == 48 and result["invalid"] == 0
    assert result["local_delivery_to_viewer"]["samples"] >= 2
    assert result["local_delivery_to_viewer"]["p95_ms"] >= 0
    assert not result["original_provider_latency_measured"]
    assert not result["production_live_enabled"]


def test_invalid_driver_and_percentiles(tmp_path):
    config, packets = dataset(tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(benchmark_websocket(config, packets, driver=99))
    assert latency_summary([])["p95_ms"] is None
    assert latency_summary([10, 20, 30]) == {"samples": 3, "p50_ms": 20, "p95_ms": 30, "max_ms": 30}
