"""Per-agent token-bucket rate limiter.

In memory and per instance: it protects each replica from loops and bursts.
A fleet-wide limit needs a shared counter (see the roadmap).
"""

from __future__ import annotations

import threading
from typing import Callable


class RateLimiter:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}  # agent -> (tokens, last_ts)

    def allow(self, agent_id: str, per_minute: int | None) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds)."""
        if per_minute is None:
            return True, 0.0
        now = self._clock()
        rate = per_minute / 60.0
        with self._lock:
            tokens, last = self._buckets.get(agent_id, (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * rate)
            if tokens >= 1.0:
                self._buckets[agent_id] = (tokens - 1.0, now)
                return True, 0.0
            self._buckets[agent_id] = (tokens, now)
            return False, (1.0 - tokens) / rate
