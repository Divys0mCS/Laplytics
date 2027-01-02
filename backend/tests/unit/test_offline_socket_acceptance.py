import asyncio

from app.live.staging.socket_acceptance import verify_offline_sockets


def test_both_buffered_fixture_adapters_over_loopback_websockets():
    report = asyncio.run(verify_offline_sockets())
    assert report["passed"] and not report["provider_connection_verified"]
    assert not report["production_live_enabled"]
    for adapter in report["adapters"]:
        assert adapter["viewers"] == adapter["viewers_observed_recovery"] == 4
        assert adapter["foreign_origin_rejected"] and adapter["fifth_viewer_rejected"]
        assert adapter["viewer_reconnected"] and adapter["source_gap_count"] == 1
        assert adapter["received"] == adapter["buffer"]["delivered"]
