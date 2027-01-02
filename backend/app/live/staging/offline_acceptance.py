"""Compare two fictional adapter paths without a provider account or network.

The shared source generates car/location examples only. The compressed path
cannot represent a foreign session identifier; deliberately out-of-scope JSON
examples therefore become malformed compressed fixtures, never valid records.
No real-world interoperability or timing report support is inferred.
"""
import asyncio
from hashlib import sha256
import json
from time import perf_counter

from app.live.ingestion import RawEvent
from app.live.signalr_adapter import SignalREnvelope
from app.live.signalr_fixture import fixture_envelope
from app.live.staging.lifecycle import run_stage
from app.live.staging.providers import AuthorizedSignalRProvider, BufferedProvider, PacketProvider
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.state import StageState


ADAPTERS = ("openf1_shaped_fixture", "compressed_signalr_fixture")


def fixture_adapter(spec, adapter, *, start=None, on_frame=None):
    if adapter not in ADAPTERS:
        raise ValueError("Unsupported offline adapter")
    source = SyntheticSoak(spec)

    async def packets():
        if start is not None:
            await start.wait()
        stream = source.packets()
        try:
            async for packet in stream:
                if packet.topic in ("v1/car_data", "v1/location"):
                    yield packet
                    # Keep parity controlled: yield between individual frames.
                    await asyncio.sleep(0)
        finally:
            await stream.aclose()

    async def envelopes():
        stream = packets()
        try:
            async for packet in stream:
                row = json.loads(packet.payload)
                # Unlike normalized JSON packets, the raw compressed format
                # has no session identity inside each record. Do not erase
                # intentionally wrong session scope when generating fixtures.
                if row["session_key"] != source.config.manifest.session.session_key:
                    yield SignalREnvelope("CarData.z", "invalid-fixture", packet.received_at)
                else:
                    yield fixture_envelope(RawEvent(packet.topic.removeprefix("v1/"), row),
                                           received_at=packet.received_at)
        finally:
            await stream.aclose()

    provider = (PacketProvider(source.config, packets) if adapter == ADAPTERS[0]
                else AuthorizedSignalRProvider(source.config, envelopes))
    if on_frame is not None:
        class ObservedProvider:
            config = provider.config
            async def frames(self):
                stream = provider.frames()
                try:
                    async for frame in stream:
                        on_frame(frame)
                        yield frame
                finally:
                    await stream.aclose()
        return source, BufferedProvider(ObservedProvider())
    return source, BufferedProvider(provider)


async def _verify(spec, adapter):
    digest = sha256()
    input_count = 0

    def observe(frame):
        nonlocal input_count
        input_count += 1
        # Compare actual normalized values and original observation time, not
        # independent local receipt time or generated timing/position reports.
        if frame.value is None:
            digest.update(b"invalid\n")
        else:
            document = frame.value.model_dump(mode="json", exclude={"received_at"})
            digest.update(json.dumps(document, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode() + b"\n")
    source, buffered = fixture_adapter(spec, adapter, on_frame=observe)
    state = StageState(source.config)
    gaps = 0
    violations = []
    begin = perf_counter()

    def reset():
        nonlocal gaps
        state.clear_current()
        gaps += 1
        if state.latest or state.traces or state.positions or state.laps:
            violations.append("gap_reset_incomplete")

    await run_stage(source.config, buffered.frames, state.consume, reset, state.report,
                    max_seconds=120, sleep=lambda _: asyncio.sleep(0))
    counts = {"accepted": state.accepted, "duplicates": state.duplicates,
              "conflicts": state.conflicts, "stale": state.stale, "invalid": state.report.invalid}
    expected = {"duplicates": source.injected_duplicates, "conflicts": source.injected_conflicts,
                "stale": source.injected_stale, "invalid": source.injected_invalid}
    buffer = buffered.diagnostics()
    if (state.report.status != "completed" or source.next_tick != spec.seconds * spec.hz
            or state.report.gap_count != len(spec.gaps) or state.report.retries != len(spec.gaps)
            or gaps != len(spec.gaps)):
        violations.append("session_or_gap_accounting")
    valid = 2 * spec.drivers * (spec.seconds * spec.hz - len(spec.gaps))
    discarded = buffer["discarded"]
    # A source gap deliberately abandons queued frames rather than presenting
    # stale observations. All normalized inputs must be accounted for even
    # when scheduling changes the exact discarded subset.
    if (sum(counts.values()) != state.report.received
            or input_count != valid + sum(expected.values())
            or not max(0, valid - discarded) <= counts["accepted"] <= valid
            or any(not max(0, value - discarded) <= counts[key] <= value
                   for key, value in expected.items())):
        violations.append("observation_accounting")
    if (buffer["enqueued"] != input_count or buffer["enqueued"] != buffer["delivered"] + buffer["discarded"]
            or buffer["delivered"] != state.report.received or buffer["overflow"]
            or buffer["idle_timeouts"] or buffer["high_water"] > buffered.capacity):
        violations.append("buffer_accounting")
    if (state.positions or state.laps or len(state.latest) != 2 * spec.drivers
            or any(len(trace) > state.trace_limit for trace in state.traces.values())):
        violations.append("fabricated_timing_or_retention")
    return {"adapter": adapter, "counts": counts, "injected": expected, "gap_resets": gaps,
            "normalized_sequence_sha256": digest.hexdigest(), "normalized_inputs": input_count, "buffer": buffer,
            "wall_seconds": round(perf_counter() - begin, 3), "violations": sorted(set(violations))}


async def verify_adapter_parity(spec):
    if spec.real_time or not 6 <= spec.seconds <= 120:
        raise ValueError("Offline parity uses 6–120 accelerated fixture seconds")
    results = [await _verify(spec, adapter) for adapter in ADAPTERS]
    same = results[0]["normalized_sequence_sha256"] == results[1]["normalized_sequence_sha256"]
    passed = same and all(not row["violations"] for row in results)
    return {"classification": "synthetic_adapter_parity_only", "passed": passed,
            "provider_connection_verified": False, "production_live_enabled": False,
            "observations_match": same, "adapters": results,
            "fixture": {"seconds": spec.seconds, "drivers": spec.drivers, "hz": spec.hz,
                        "gaps": list(spec.gaps)},
            "limitations": ["OpenF1-shaped JSON fixture, not a provider connection or MQTT handshake.",
                            "Compressed fixture frames are generated locally, not recorded SignalR traffic.",
                            "Timing reports intentionally excluded; receipt time is not network latency.",
                            "Gap-time queued observations may be intentionally discarded, with explicit accounting.",
                            "Actual authorized provider evidence remains required."]}
