"""Bounded in-process shadow counters; no identities, values or telemetry retention."""
from collections import Counter, deque
from math import ceil, isfinite
from time import perf_counter_ns

REASONS=frozenset({"estimated","no_clean_history","out_of_domain","stale_report","gate_blocked"})


class Monitor:
    def __init__(self, *, capacity=512):
        if type(capacity) is not int or not 1<=capacity<=4096:
            raise ValueError("Invalid monitoring capacity")
        self._latencies=deque(maxlen=capacity)
        self._counts=Counter()

    def record(self, reason: str, elapsed_ms: float):
        if reason not in REASONS or not isfinite(elapsed_ms) or elapsed_ms<0:
            raise ValueError("Invalid observation")
        self._counts[reason]+=1
        self._latencies.append(elapsed_ms)

    def timed(self, operation):
        start=perf_counter_ns()
        reason,value=operation()
        self.record(reason,(perf_counter_ns()-start)/1_000_000)
        return value

    def summary(self):
        values=sorted(self._latencies)
        total=sum(self._counts.values())
        return {"attempts":total,"outcomes":{r:self._counts[r] for r in sorted(REASONS)},
                "abstention_fraction":1-self._counts["estimated"]/total if total else None,
                "latency_window_count":len(values),
                "latency_p95_ms":values[ceil(.95*len(values))-1] if values else None,
                "latency_max_ms":max(values,default=None)}
