"""Bounded, process-local coordination for historical provider requests."""

from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError
from threading import Lock
from time import monotonic


class ProviderBusy(Exception):
    """The local upstream budget or concurrency limit was reached."""


class OpenF1Gateway:
    def __init__(self, fetch, clock=monotonic):
        self.fetch = fetch
        self.clock = clock
        self.lock = Lock()
        self.starts = deque()
        self.pending = {}
        self.cache = OrderedDict()

    def get(self, endpoint, parameters):
        key = endpoint, tuple(sorted(parameters.items()))
        with self.lock:
            now = self.clock()
            cached = self.cache.pop(key, None)
            if cached and cached[0] > now:
                self.cache[key] = cached
                return cached[1]

            flight = self.pending.get(key)
            leader = flight is None
            if leader:
                while self.starts and self.starts[0] <= now - 60:
                    self.starts.popleft()
                if (len(self.pending) >= 2 or len(self.starts) >= 30
                        or sum(t > now - 1 for t in self.starts) >= 3):
                    raise ProviderBusy()
                self.starts.append(now)
                flight = self.pending[key] = Future()

        if not leader:
            try:
                return flight.result(timeout=20)
            except TimeoutError as exc:
                raise ProviderBusy() from exc

        try:
            result = self.fetch(endpoint, parameters)
            with self.lock:
                self.cache[key] = (self.clock() + 600, result)
                if len(self.cache) > 64:
                    self.cache.popitem(last=False)
            flight.set_result(result)
            return result
        except BaseException as exc:
            flight.set_exception(exc)
            raise
        finally:
            with self.lock:
                del self.pending[key]
