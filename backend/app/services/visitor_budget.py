"""Per-process request admission for the public historical API."""

from collections import deque
from math import ceil
from threading import Lock
from time import monotonic


class VisitorBudget:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.requests = deque()
        self.counts = {}

    def admit(self, peer):
        """Return zero on admission or a retry delay in seconds."""
        with self.lock:
            now = self.clock()
            while self.requests and self.requests[0][0] <= now - 60:
                _, expired_peer = self.requests.popleft()
                self.counts[expired_peer] -= 1
                if not self.counts[expired_peer]:
                    del self.counts[expired_peer]
            if len(self.requests) >= 240:
                return max(1, ceil(self.requests[0][0] + 60 - now))
            if self.counts.get(peer, 0) >= 60:
                oldest = next(start for start, owner in self.requests if owner == peer)
                return max(1, ceil(oldest + 60 - now))
            self.requests.append((now, peer))
            self.counts[peer] = self.counts.get(peer, 0) + 1
            return 0
