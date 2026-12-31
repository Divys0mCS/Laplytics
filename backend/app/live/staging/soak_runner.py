"""Aggregate-only synthetic reliability measurements, never a real feed benchmark."""
import asyncio
from collections import deque
from dataclasses import asdict
import json
from math import ceil
from time import perf_counter

from fastapi.encoders import jsonable_encoder

from app.live.staging.lifecycle import run_stage
from app.live.staging.research_gate import research_status
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.state import StageState

MAX_SNAPSHOT_BYTES = 1024 * 1024


async def run_soak(spec: SoakSpec, *, max_wall_seconds: float | None = None) -> dict:
    source = SyntheticSoak(spec)
    state = StageState(source.config)
    probe_latencies = deque(maxlen=512)
    probes = 0
    last_probe_tick = -spec.hz
    gap_resets = 0
    peak = dict(trace_samples=0, lap_reports=0, latest_channels=0, positions=0, snapshot_bytes=0)
    violations = set()

    def probe():
        nonlocal probes
        started = perf_counter()
        snapshot = state.snapshot(1, 2 if spec.drivers > 1 else None)
        snapshot["research"] = research_status(state)
        size = len(json.dumps(jsonable_encoder(snapshot), separators=(",", ":")).encode())
        probe_latencies.append((perf_counter() - started) * 1000)
        probes += 1
        retained = {
            "trace_samples": sum(map(len, state.traces.values())),
            "lap_reports": sum(map(len, state.laps.values())),
            "latest_channels": len(state.latest),
            "positions": len(state.positions),
            "snapshot_bytes": size,
        }
        for key, value in retained.items():
            peak[key] = max(peak[key], value)
        if (len(snapshot["drivers"]) != spec.drivers
            or any(len(t) > state.trace_limit for t in state.traces.values())
            or any(len(l) > state.lap_limit for l in state.laps.values())
            or retained["trace_samples"] > spec.drivers * state.trace_limit
            or retained["lap_reports"] > spec.drivers * state.lap_limit
            or retained["latest_channels"] > 2 * spec.drivers
            or retained["positions"] > spec.drivers
            or size > MAX_SNAPSHOT_BYTES):
            violations.add("retention_or_snapshot_bound")
        if snapshot["research"]["enabled"] or snapshot["research"]["training_eligible"]:
            violations.add("unexpected_inference")

    def consume(packet):
        nonlocal last_probe_tick
        state.consume(packet)
        if source.next_tick >= last_probe_tick + spec.hz:
            last_probe_tick = source.next_tick
            probe()

    def clear():
        nonlocal gap_resets
        state.clear_current()
        gap_resets += 1
        if state.latest or state.traces or state.laps or state.positions or state.last_receipt is not None:
            violations.add("gap_reset_incomplete")
        probe()

    start = perf_counter()
    budget = min(21600, max(120, spec.seconds * 2 + 30)) if max_wall_seconds is None else max_wall_seconds
    await run_stage(source.config, source.packets, consume, clear, state.report,
                    max_seconds=budget, sleep=asyncio.sleep if spec.real_time else lambda _: asyncio.sleep(0))
    probe()
    elapsed = perf_counter() - start
    counts = {"accepted": state.accepted, "duplicates": state.duplicates, "conflicts": state.conflicts,
              "stale": state.stale, "invalid": state.report.invalid}
    if (state.report.status != "completed" or source.next_tick != spec.seconds * spec.hz):
        violations.add("session_incomplete")
    if (source.skipped_ticks != len(spec.gaps) or state.report.gap_count != source.skipped_ticks
        or gap_resets != source.skipped_ticks or state.report.retries != source.skipped_ticks):
        violations.add("gap_accounting")
    expected = {"duplicates": source.injected_duplicates, "conflicts": source.injected_conflicts,
                "stale": source.injected_stale, "invalid": source.injected_invalid}
    if (sum(counts.values()) != state.report.received or state.report.received != source.emitted
        or any(counts[key] != value for key, value in expected.items())):
        violations.add("packet_accounting")
    sorted_latencies = sorted(probe_latencies)
    return {
        "classification": "synthetic_in_process_only",
        "passed": not violations,
        "violations": sorted(violations),
        "spec": asdict(spec),
        "report": state.report.diagnostics(),
        "packets": counts | {"emitted": source.emitted},
        "injected": expected | {"skipped_ticks": source.skipped_ticks},
        "gap_resets": gap_resets,
        "sampled_high_water": peak,
        "wall_seconds": round(elapsed, 3),
        "packets_per_wall_second": round(source.emitted / elapsed, 1) if elapsed else None,
        "snapshot_probes": probes,
        "snapshot_p95_ms_last_512": round(sorted_latencies[ceil(.95 * len(sorted_latencies)) - 1], 3),
        "limitations": ["No provider, network, database or browser traffic measured.",
                        "Snapshot latency includes local serialization, not transport latency.",
                        "High-water values are sampled; configured state bounds enforce retention.",
                        "Synthetic timing advances independently of wall time; not actual F1 performance."],
    }
