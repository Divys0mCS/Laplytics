"""Fake MQTT callback -> normalized evidence -> bounded sample assessment.

No connection to a broker occurs. Even a valid shaped report cannot prove real
access, actual source timestamps, or F1 data quality.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.evidence import EvidenceMonitor
from app.live.staging.lifecycle import run_stage
from app.live.staging.provider_validation import result_for
from app.live.staging.state import StageState
from app.live.staging.transport import OpenF1Transport, TOPICS
from test_staging_config import stage_manifest
from test_staging_transport import FakeClient


def test_fake_mqtt_callback_to_validated_aggregate_report():
    async def run():
        now = datetime.now(timezone.utc)
        old_manifest = stage_manifest()
        manifest = old_manifest.model_copy(update={"session": old_manifest.session.model_copy(
            update={"starts_at": now - timedelta(seconds=30), "ends_at": now + timedelta(minutes=5)})})
        config = StageConfig(manifest, SourceMode.PROVIDER, LiveAccessPolicy(True, "synthetic approval"), "fake token")

        class ShapedClient(FakeClient):
            def loop_start(self):
                reason = SimpleNamespace(is_failure=False)
                self.on_connect(self, None, None, reason, None)
                self.on_subscribe(self, None, 1, [reason] * len(TOPICS), None)
                date = (now - timedelta(seconds=1)).isoformat()
                base = {"session_key": 42, "meeting_key": 7, "driver_number": 11, "date": date}
                for topic, row in zip(TOPICS, (
                    base | {"speed": 200, "throttle": 0, "brake": 0, "n_gear": 4, "rpm": 8000},
                    base | {"x": 0, "y": 5},
                    base | {"lap_number": 1, "date_start": date, "lap_duration": 90},
                    base | {"position": 1},
                )):
                    msg = SimpleNamespace(topic=topic, payload=json.dumps(row).encode(), retain=False)
                    self.on_message(self, None, msg)
        client = ShapedClient()
        transport = OpenF1Transport(config, client_factory=lambda: client)
        monitor = EvidenceMonitor(StageState(config))
        await run_stage(config, transport.packets, monitor.consume, monitor.clear_current, monitor.state.report,
                        max_seconds=.2, max_retries=0)
        result = result_for(monitor, transport.metrics.summary(), 120, clock_confirmed=True)
        assert client.stopped and result["stage"]["received"] == 4
        assert result["checks"]["confirmed_transport"] and result["checks"]["transport_accounting"]
        assert result["checks"]["position_report_observed"] and result["checks"]["lap_duration_report_observed"]
        assert result["evidence"]["drivers_with_fresh_car_and_location"] == 1
        assert not result["checks"]["sample_window_elapsed"]
        assert not result["checks"]["car_and_location_volume"]
        assert result["assessment"] == "needs_review" and not result["provider_connection_verified"]
        assert result["evidence"]["topics"]["v1/laps"]["source_age"]["sample_count_last_1024"] == 0
        assert "fake token" not in str(result) and "synthetic approval" not in str(result)
    asyncio.run(run())
