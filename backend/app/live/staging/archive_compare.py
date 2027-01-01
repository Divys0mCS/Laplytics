"""Independent raw-record checks of the stage's measured sample analytics."""
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from itertools import groupby
import json
from math import fsum, isclose

from app.live.access import SourceMode
from app.live.staging.state import StageState
from app.live.staging.transport import Packet


def verify_analytics(config, packets, *, driver, reference, now=None, state_factory=StageState):
    """Simulate receipt clocks only; compare original archived values without lookahead."""
    now = now or datetime.now(timezone.utc)
    config.require(now=now)
    if (config.mode != SourceMode.REPLAY or not packets or driver == reference or
        not {driver, reference} <= config.manifest.driver_numbers):
        raise ValueError("Two distinct archived drivers required")
    state = state_factory(config)
    state.report.status = "streaming"
    start = packets[0].observed_at
    latest = {}
    histories = defaultdict(deque)
    mismatches = Counter()
    checks = Counter()
    compared = unavailable = checkpoints = truncated = 0

    def equal(field, actual, expected):
        checks[field] += 1
        if expected is None or actual is None or isinstance(expected, bool):
            matched = actual is expected
        elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)) and not isinstance(actual, bool):
            matched = isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-9)
        else:
            matched = actual == expected
        if not matched:
            mismatches[field] += 1

    def recent(item, cursor):
        # Virtual delivery at 1x. Source age and local receipt age are therefore
        # both the elapsed archive time, and receipt freshness is the tighter gate.
        return item is not None and timedelta(0) <= cursor-item[0] <= timedelta(seconds=5)

    def values(rows, field):
        return [r[field] for _, r in rows if r.get(field) is not None]

    def verify(cursor):
        nonlocal compared, unavailable, checkpoints, truncated
        checkpoints += 1
        snap = state.snapshot(driver, reference, now=now+(cursor-start))
        analytics = snap["analytics"]
        selected = latest.get((driver, "v1/car_data"))
        other = latest.get((reference, "v1/car_data"))
        trace = histories[driver]
        window = list(trace)
        if len(window) > 240:  # Contractually bounded trace may truncate a dense window.
            truncated += 1
            window = window[-240:]
        speed = values(window, "speed")
        throttle = values(window, "throttle")
        brake = values(window, "brake")
        delta = (selected[1]["speed"]-other[1]["speed"]
                 if recent(selected, cursor) and recent(other, cursor)
                 and abs((selected[0]-other[0]).total_seconds()) <= .5
                 and selected[1].get("speed") is not None and other[1].get("speed") is not None else None)
        compared += delta is not None
        unavailable += delta is None
        expected = {"samples": len(window), "mean_speed": fsum(speed)/len(speed) if speed else None,
                    "peak_speed": max(speed, default=None),
                    "mean_throttle": fsum(throttle)/len(throttle) if throttle else None,
                    "brake_sample_percent": 100*sum(v == 100 for v in brake)/len(brake) if brake else None,
                    "aligned_speed_delta": delta, "current": recent(selected, cursor)}
        for field, value in expected.items():
            equal(field, analytics[field], value)
        for row in snap["drivers"]:
            number = row["driver"]["driver_number"]
            car = latest.get((number, "v1/car_data"))
            loc = latest.get((number, "v1/location"))
            for source, label in ((car, "car"), (loc, "location")):
                actual = row[label]
                equal(label+"_availability", actual is not None, recent(source, cursor))
                if recent(source, cursor) and actual:
                    equal(label+"_timestamp", datetime.fromisoformat(actual["observed_at"]), source[0])
                    raw = source[1]
                    fields = ({"speed_kph": "speed", "throttle_pct": "throttle", "rpm": "rpm", "gear": "n_gear"}
                              if label == "car" else {x:x for x in ("x", "y", "z")})
                    for channel, field in fields.items():
                        equal(label+"_"+channel, actual["channels"].get(channel), raw.get(field))
                    if label == "car":
                        expected_brake = None if raw.get("brake") is None else raw["brake"] == 100
                        equal("car_brake_active", actual["channels"]["brake_active"], expected_brake)

    prior_bucket = None
    last_cursor = None
    for cursor, group in groupby(packets, key=lambda row: row.observed_at):
        if last_cursor is not None and cursor < last_cursor:
            raise ValueError("Archive must be in source-time order")
        for packet in group:
            raw = json.loads(packet.payload)
            number = raw["driver_number"]
            key = (number, packet.topic)
            state.consume(Packet(packet.topic, packet.payload, now+(cursor-start)))
            # Reference only first observation at a driver/topic timestamp;
            # subsequent duplicates or conflicts must not change accepted values.
            if key not in latest or latest[key][0] < cursor:
                latest[key] = (cursor, raw)
                if packet.topic == "v1/car_data":
                    history = histories[number]
                    history.append((cursor, raw))
                    while history and cursor-history[0][0] > timedelta(seconds=15):
                        history.popleft()
        bucket = int((cursor-start).total_seconds())
        if bucket != prior_bucket or cursor == packets[-1].observed_at:
            verify(cursor)
            prior_bucket = bucket
        last_cursor = cursor
    passed = (checkpoints >= 2 and compared >= 1 and not mismatches and not truncated
              and not state.conflicts and not state.stale)
    return {"classification": "private_historical_analytics_crosscheck", "assessment": "passed" if passed else "limited_or_mismatch",
            "checkpoints": checkpoints, "comparisons_available": compared, "comparisons_unavailable": unavailable,
            "total_checks": sum(checks.values()), "mismatch_counts": dict(mismatches),
            "truncated_reference_windows": truncated, "input_conflicts": state.conflicts, "input_stale": state.stale,
            "source_accuracy_verified": False, "original_receipt_verified": False,
            "production_live_enabled": False, "real_ml_enabled": False}
